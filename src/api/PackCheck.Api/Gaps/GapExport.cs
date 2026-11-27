using System.Globalization;
using System.Reflection;
using System.Text;
using MigraDoc.DocumentObjectModel;
using MigraDoc.DocumentObjectModel.Tables;
using MigraDoc.Rendering;
using PackCheck.Api.Ask;
using PdfSharp.Fonts;

namespace PackCheck.Api.Gaps;

/// <summary>The gap matrix as a CSV file or a PDF report (#24), made from a saved report so it matches the screen.</summary>
public static class GapExport
{
    private static readonly string[] Order = [GapStatus.Missing, GapStatus.Expired, GapStatus.Partial, GapStatus.Met, GapStatus.Error];

    /// <summary>Requirements with gaps first, keeping the principal's order within each status (as on screen, WEB-6).</summary>
    public static IEnumerable<GapItem> Sorted(GapReport report)
    {
        ArgumentNullException.ThrowIfNull(report);
        return report.Items.Select((item, i) => (item, i))
            .OrderBy(x => Array.IndexOf(Order, x.item.Status) is var r && r < 0 ? Order.Length : r)
            .ThenBy(x => x.i)
            .Select(x => x.item);
    }

    public static string FileName(GapReport report, string extension)
    {
        ArgumentNullException.ThrowIfNull(report);
        return $"packcheck-gaps-{report.Document}-{report.CheckDate:yyyy-MM-dd}.{extension}";
    }

    /// <summary>Each cited document once, with its page, sheet or section, as /ask cites them (ASK-5).</summary>
    public static string Evidence(IEnumerable<Citation> citations) => string.Join("; ", citations
        .Select(c => c.File + (c.Page is { } p
            ? $" p. {p}"
            : c.Sheet is not null ? $" (sheet {c.Sheet})" : c.Section is not null ? $" ({c.Section.Split(" > ")[^1]})" : ""))
        .Distinct(StringComparer.Ordinal));

    // ---------------------------------------------------------------- CSV

    public static readonly string[] CsvHeader =
    [
        "Kind", "ID", "Principal page", "Category", "Requirement", "Condition", "Status", "Applies", "Reason", "Evidence",
        "Pack problems used",
    ];

    /// <summary>
    /// One row per requirement, then one per pack problem outside the principal's requirements (GAP-9). RFC 4180 quoting,
    /// a UTF-8 byte order mark so Excel reads it as UTF-8, and cells that a spreadsheet would run as a formula are
    /// defused (PDF-3).
    /// </summary>
    public static byte[] Csv(GapReport report)
    {
        ArgumentNullException.ThrowIfNull(report);
        var findings = report.PackFindings.ToDictionary(u => u.Finding.Id, u => u.Finding, StringComparer.Ordinal);
        var sb = new StringBuilder();
        Line(sb, CsvHeader);
        foreach (var item in Sorted(report))
        {
            var used = item.PackFindings.Where(findings.ContainsKey).Select(id => $"{id}: {findings[id].Reason}");
            Line(sb, ["Requirement", item.Id, item.PrincipalPage.ToString(CultureInfo.InvariantCulture), item.Category, item.Requirement,
                item.Condition ?? "", item.Status, item.Applies, item.Reason, Evidence(item.Citations), string.Join(" | ", used)]);
        }

        foreach (var use in report.PackFindings.Where(u => u.OutsideRequirements))
        {
            var f = use.Finding;
            Line(sb, ["Outside the requirements", f.Id, "", f.Category, "", "", f.Status, "", f.Reason,
                f.File + Where(f).TrimStart(','), ""]);
        }

        return [.. Encoding.UTF8.GetPreamble(), .. Encoding.UTF8.GetBytes(sb.ToString())];
    }

    private static void Line(StringBuilder sb, IEnumerable<string> cells) =>
        sb.Append(string.Join(',', cells.Select(Cell))).Append("\r\n");

    /// <summary>One CSV cell: quoted when needed, and never starting with a formula character.</summary>
    public static string Cell(string value)
    {
        ArgumentNullException.ThrowIfNull(value);
        if (value.Length > 0 && "=+-@\t\r".Contains(value[0], StringComparison.Ordinal))
        {
            value = "'" + value;
        }

        return value.IndexOfAny([',', '"', '\r', '\n']) >= 0 ? $"\"{value.Replace("\"", "\"\"", StringComparison.Ordinal)}\"" : value;
    }

    // ---------------------------------------------------------------- PDF

    private const string Font = "Liberation Sans";
    private static readonly Color Ink = Color.FromRgb(0x1c, 0x24, 0x30);
    private static readonly Color Muted = Color.FromRgb(0x5d, 0x6b, 0x7c);
    private static readonly Color Line_ = Color.FromRgb(0xdd, 0xe2, 0xe8);
    private static readonly Color Accent = Color.FromRgb(0x1f, 0x5f, 0xa8);

    private static readonly Dictionary<string, (Color Fill, Color Text)> StatusColours = new(StringComparer.Ordinal)
    {
        [GapStatus.Met] = (Color.FromRgb(0xe4, 0xf4, 0xe8), Color.FromRgb(0x1c, 0x5a, 0x2c)),
        [GapStatus.Partial] = (Color.FromRgb(0xff, 0xf4, 0xd6), Color.FromRgb(0x6b, 0x4f, 0x00)),
        [GapStatus.Missing] = (Color.FromRgb(0xfd, 0xe4, 0xe2), Color.FromRgb(0x8c, 0x1d, 0x16)),
        [GapStatus.Expired] = (Color.FromRgb(0xf3, 0xe3, 0xf7), Color.FromRgb(0x5e, 0x1f, 0x72)),
        [GapStatus.Error] = (Color.FromRgb(0xee, 0xee, 0xee), Color.FromRgb(0x5d, 0x6b, 0x7c)),
    };

    /// <summary>
    /// A branded A4 landscape report: who it's for, the principal, the check date, summary counts, the matrix, and the
    /// problems outside the principal's requirements, with page numbers and a reminder that a person signs it off.
    /// </summary>
    public static byte[] Pdf(GapReport report)
    {
        ArgumentNullException.ThrowIfNull(report);
        EmbeddedFonts.Register();

        var doc = new Document();
        doc.Info.Title = $"PackCheck gap report: {report.Title}";
        doc.Info.Author = "PackCheck";
        var normal = doc.Styles[StyleNames.Normal]!;
        normal.Font.Name = Font;
        normal.Font.Size = 8.5;
        normal.Font.Color = Ink;

        var section = doc.AddSection();
        section.PageSetup = doc.DefaultPageSetup.Clone();
        // A4 landscape, set by size: setting Orientation after PageFormat still drew portrait pages.
        section.PageSetup.PageWidth = Unit.FromCentimeter(29.7);
        section.PageSetup.PageHeight = Unit.FromCentimeter(21);
        section.PageSetup.TopMargin = Unit.FromCentimeter(1.5);
        section.PageSetup.BottomMargin = Unit.FromCentimeter(1.5);
        section.PageSetup.LeftMargin = Unit.FromCentimeter(1.5);
        section.PageSetup.RightMargin = Unit.FromCentimeter(1.5);

        var footer = section.Footers.Primary.AddParagraph();
        footer.Format.Font.Size = 7;
        footer.Format.Font.Color = Muted;
        footer.AddText("PackCheck prepares and checks the evidence. A person still signs it off.   Page ");
        footer.AddPageField();
        footer.AddText(" of ");
        footer.AddNumPagesField();

        var brand = section.AddParagraph("PackCheck");
        brand.Format.Font.Size = 10;
        brand.Format.Font.Bold = true;
        brand.Format.Font.Color = Accent;

        var title = section.AddParagraph("Gap report");
        title.Format.Font.Size = 18;
        title.Format.Font.Bold = true;
        title.Format.SpaceAfter = Unit.FromPoint(4);

        Fact(section, "Supplier", report.Supplier ?? "(not set)");
        Fact(section, "Principal's requirements", $"{report.Title} ({report.Publisher}), {report.Items.Count} requirements");
        Fact(section, "Check date", report.CheckDate.ToString("d MMMM yyyy", CultureInfo.InvariantCulture));
        Fact(section, "Checked", report.CheckedAt?.ToString("d MMMM yyyy, h:mm tt 'UTC'", CultureInfo.InvariantCulture) ?? "(time not recorded)");

        Summary(section, report);
        Matrix(section, report);
        Outside(section, report);

        var renderer = new PdfDocumentRenderer { Document = doc };
        renderer.RenderDocument();
        using var stream = new MemoryStream();
        renderer.PdfDocument.Save(stream, closeStream: false);
        return stream.ToArray();
    }

    private static void Fact(Section section, string label, string value)
    {
        var p = section.AddParagraph();
        p.Format.SpaceAfter = Unit.FromPoint(1);
        var l = p.AddFormattedText(label + ":  ");
        l.Color = Muted;
        p.AddText(value);
    }

    private static void Summary(Section section, GapReport report)
    {
        var heading = section.AddParagraph("Summary");
        Heading(heading);
        var table = section.AddTable();
        table.Borders.Color = Line_;
        table.Borders.Width = 0.5;
        var statuses = Order.Where(s => report.Summary.ByStatus.GetValueOrDefault(s) > 0).ToList();
        foreach (var _ in statuses)
        {
            table.AddColumn(Unit.FromCentimeter(3));
        }

        var label = table.AddRow();
        var count = table.AddRow();
        for (var i = 0; i < statuses.Count; i++)
        {
            var (fill, text) = StatusColours[statuses[i]];
            label.Cells[i].Shading.Color = fill;
            count.Cells[i].Shading.Color = fill;
            var l = label.Cells[i].AddParagraph(statuses[i]);
            l.Format.Font.Color = text;
            var c = count.Cells[i].AddParagraph(report.Summary.ByStatus[statuses[i]].ToString(CultureInfo.InvariantCulture));
            c.Format.Font.Size = 14;
            c.Format.Font.Bold = true;
            c.Format.Font.Color = text;
        }

        var outside = report.PackFindings.Count(u => u.OutsideRequirements);
        var note = section.AddParagraph(
            $"{report.Items.Count} requirements. " +
            (outside > 0 ? $"{outside} problems found in the pack are outside the principal's requirements (listed after the table)." : ""));
        note.Format.Font.Color = Muted;
        note.Format.SpaceBefore = Unit.FromPoint(4);
    }

    private static void Matrix(Section section, GapReport report)
    {
        Heading(section.AddParagraph("Requirements, gaps first"));
        var table = section.AddTable();
        table.Borders.Color = Line_;
        table.Borders.Width = 0.5;
        table.TopPadding = Unit.FromPoint(2);
        table.BottomPadding = Unit.FromPoint(2);
        foreach (var cm in new[] { 1.7, 7.0, 1.9, 9.6, 6.5 })
        {
            table.AddColumn(Unit.FromCentimeter(cm));
        }

        var head = table.AddRow();
        head.HeadingFormat = true;
        head.Shading.Color = Color.FromRgb(0xf6, 0xf7, 0xf9);
        string[] names = ["ID", "Requirement", "Status", "Why", "Evidence"];
        for (var i = 0; i < names.Length; i++)
        {
            var p = head.Cells[i].AddParagraph(names[i]);
            p.Format.Font.Bold = true;
            p.Format.Font.Color = Muted;
        }

        foreach (var item in Sorted(report))
        {
            var row = table.AddRow();
            var id = row.Cells[0].AddParagraph(item.Id);
            id.AddLineBreak();
            id.AddFormattedText($"p. {item.PrincipalPage}").Color = Muted;
            row.Cells[1].AddParagraph(item.Requirement);
            if (!string.IsNullOrWhiteSpace(item.Condition))
            {
                var c = row.Cells[1].AddParagraph("Applies " + LowerFirst(item.Condition));
                c.Format.Font.Color = Muted;
                c.Format.Font.Size = 7.5;
            }

            var (fill, text) = StatusColours.GetValueOrDefault(item.Status, StatusColours[GapStatus.Error]);
            row.Cells[2].Shading.Color = fill;
            var s = row.Cells[2].AddParagraph(item.Status);
            s.Format.Font.Bold = true;
            s.Format.Font.Color = text;
            if (item.Applies != Applies.Yes)
            {
                var a = row.Cells[2].AddParagraph(item.Applies == Applies.No ? "doesn't apply" : "may not apply");
                a.Format.Font.Size = 7;
                a.Format.Font.Color = text;
            }

            row.Cells[3].AddParagraph(item.Reason);
            row.Cells[4].AddParagraph(Evidence(item.Citations));
        }
    }

    private static void Outside(Section section, GapReport report)
    {
        var outside = report.PackFindings.Where(u => u.OutsideRequirements).ToList();
        if (outside.Count == 0)
        {
            return;
        }

        Heading(section.AddParagraph("Outside the principal's requirements"));
        var intro = section.AddParagraph("Problems found in the pack that none of these requirements asks about. A reviewer should still see them.");
        intro.Format.Font.Color = Muted;
        intro.Format.SpaceAfter = Unit.FromPoint(4);
        foreach (var f in outside.Select(u => u.Finding))
        {
            var p = section.AddParagraph();
            p.Format.SpaceAfter = Unit.FromPoint(3);
            var status = p.AddFormattedText($"{f.Status}  ");
            status.Bold = true;
            status.Color = StatusColours.GetValueOrDefault(f.Status, StatusColours[GapStatus.Error]).Text;
            p.AddText(f.Reason + "  ");
            p.AddFormattedText($"({f.File}{Where(f)})").Color = Muted;
        }
    }

    /// <summary>Where a pack finding is: a page for PDFs and images, otherwise its sheet or section (ASK-5).</summary>
    public static string Where(PackFinding f)
    {
        ArgumentNullException.ThrowIfNull(f);
        var ext = Path.GetExtension(f.File).ToUpperInvariant();
        if (ext is not (".DOCX" or ".XLSX") && f.Page is { } page)
        {
            return $", p. {page}";
        }

        return f.Sheet is not null ? $", sheet {f.Sheet}" : f.Section is not null ? $", {f.Section.Split(" > ")[^1]}" : "";
    }

    private static void Heading(Paragraph p)
    {
        p.Format.Font.Size = 11;
        p.Format.Font.Bold = true;
        p.Format.SpaceBefore = Unit.FromPoint(12);
        p.Format.SpaceAfter = Unit.FromPoint(5);
        p.Format.KeepWithNext = true;
    }

    private static string LowerFirst(string s) => s.Length == 0 ? s : char.ToLowerInvariant(s[0]) + s[1..];
}

/// <summary>Liberation Sans, embedded in the API (Fonts/README.md), so PDFs look the same on every platform (PDF-2).</summary>
public sealed class EmbeddedFonts : IFontResolver
{
    private const string Regular = "LiberationSans-Regular";
    private const string Bold = "LiberationSans-Bold";
    private static readonly Lock Gate = new();

    public static void Register()
    {
        lock (Gate)
        {
            GlobalFontSettings.FontResolver ??= new EmbeddedFonts();
        }
    }

    public FontResolverInfo? ResolveTypeface(string familyName, bool bold, bool italic) =>
        new(bold ? Bold : Regular, mustSimulateBold: false, mustSimulateItalic: italic);

    public byte[]? GetFont(string faceName)
    {
        var assembly = typeof(EmbeddedFonts).Assembly;
        var name = assembly.GetManifestResourceNames().FirstOrDefault(n => n.EndsWith($".{faceName}.ttf", StringComparison.Ordinal));
        if (name is null)
        {
            return null;
        }

        using var stream = assembly.GetManifestResourceStream(name)!;
        using var copy = new MemoryStream();
        stream.CopyTo(copy);
        return copy.ToArray();
    }
}
