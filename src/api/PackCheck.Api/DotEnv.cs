namespace PackCheck.Api;

/// <summary>
/// Reads the repo's .env file in Development, so the API and the Python tools share one settings file.
/// Values already set (environment variables, appsettings) win. Never used in Azure, where settings come
/// from the app's configuration.
/// </summary>
public static class DotEnv
{
    public static IReadOnlyDictionary<string, string> Parse(IEnumerable<string> lines)
    {
        ArgumentNullException.ThrowIfNull(lines);
        var values = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (var raw in lines)
        {
            var line = raw.Trim();
            var eq = line.IndexOf('=', StringComparison.Ordinal);
            if (line.Length == 0 || line.StartsWith('#') || eq <= 0)
            {
                continue;
            }

            var value = line[(eq + 1)..].Trim();
            if (value.Length >= 2 && (value[0] == '"' || value[0] == '\'') && value[^1] == value[0])
            {
                value = value[1..^1];
            }

            values[line[..eq].Trim()] = value;
        }

        return values;
    }

    /// <summary>The nearest .env in <paramref name="start"/> or a folder above it, if any.</summary>
    public static FileInfo? Find(string start)
    {
        for (var dir = new DirectoryInfo(start); dir is not null; dir = dir.Parent)
        {
            var file = new FileInfo(Path.Combine(dir.FullName, ".env"));
            if (file.Exists)
            {
                return file;
            }
        }

        return null;
    }

    public static void AddDotEnv(this ConfigurationManager configuration, string contentRoot)
    {
        ArgumentNullException.ThrowIfNull(configuration);
        if (Find(contentRoot) is not { } file)
        {
            return;
        }

        var missing = Parse(File.ReadAllLines(file.FullName))
            .Where(kv => string.IsNullOrEmpty(configuration[kv.Key]))
            .Select(kv => new KeyValuePair<string, string?>(kv.Key, kv.Value));
        configuration.AddInMemoryCollection(missing.ToList());
    }
}
