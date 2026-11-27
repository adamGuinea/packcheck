import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./Layout";
import { AskPage } from "./pages/AskPage";
import { ExpiriesPage } from "./pages/ExpiriesPage";
import { GapsPage } from "./pages/GapsPage";
import { PackPage } from "./pages/PackPage";
import { ResultsPage } from "./pages/ResultsPage";

export const SCREENS = [
  { path: "/pack", label: "Pack" },
  { path: "/ask", label: "Ask" },
  { path: "/gaps", label: "Gap matrix" },
  { path: "/expiries", label: "Expiries" },
  { path: "/results", label: "Results" },
] as const;

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Navigate to="/pack" replace />} />
        <Route path="/pack" element={<PackPage />} />
        <Route path="/ask" element={<AskPage />} />
        <Route path="/gaps" element={<GapsPage />} />
        <Route path="/expiries" element={<ExpiriesPage />} />
        <Route path="/results" element={<ResultsPage />} />
        <Route path="*" element={<Navigate to="/pack" replace />} />
      </Route>
    </Routes>
  );
}
