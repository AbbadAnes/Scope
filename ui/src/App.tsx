import { NavLink, Route, Routes } from "react-router-dom";
import Coverage from "./pages/Coverage";
import Crawler from "./pages/Crawler";
import Domains from "./pages/Domains";
import Alerts from "./pages/Alerts";
import Annotations from "./pages/Annotations";
import Monitoring from "./pages/Monitoring";
import MonitoringPagesX from "./pages/MonitoringPagesX";
import MonitoringSearchDomain from "./pages/MonitoringSearchDomain";
import PageDetail from "./pages/PageDetail";
import SearchPages from "./pages/SearchPages";
import Settings from "./pages/Settings";
import LeadsDashboard, { LeadsRunsList } from "./pages/leads/LeadsDashboard";
import LeadsRunNew from "./pages/leads/LeadsRunNew";
import LeadsB2BList from "./pages/leads/LeadsB2BList";
import LeadsB2BDetail from "./pages/leads/LeadsB2BDetail";
import LeadsB2CList from "./pages/leads/LeadsB2CList";
import LeadsB2CDetail from "./pages/leads/LeadsB2CDetail";
import LeadsDelta from "./pages/leads/LeadsDelta";
import LeadsAngles from "./pages/leads/LeadsAngles";
import LeadsSettings from "./pages/leads/LeadsSettings";

function App() {
  return (
    <div className="page">
      <header className="hero">
        <div>
          <div className="brand">ScamScope</div>
          <div className="subtitle">Vertical risk search (MVP skeleton)</div>
        </div>
        <nav className="nav">
          <NavLink to="/" end>
            Pages
          </NavLink>
          <NavLink to="/domains">Domains</NavLink>
          <NavLink to="/monitoring">Monitoring</NavLink>
          <NavLink to="/crawler">Crawler</NavLink>
          <NavLink to="/coverage">Coverage</NavLink>
          <NavLink to="/alerts">Alertes</NavLink>
          <NavLink to="/annotations">Annotations</NavLink>
          <NavLink to="/leads">Leads</NavLink>
          <NavLink to="/settings">Settings</NavLink>
        </nav>
      </header>
      <main className="content">
        <Routes>
          <Route path="/" element={<SearchPages />} />
          <Route path="/domains" element={<Domains />} />
          <Route path="/monitoring" element={<Monitoring />}>
            <Route index element={<MonitoringSearchDomain />} />
            <Route path="pages-x" element={<MonitoringPagesX />} />
            <Route path="search-domain" element={<MonitoringSearchDomain />} />
          </Route>
          <Route path="/crawler" element={<Crawler />} />
          <Route path="/page" element={<PageDetail />} />
          <Route path="/coverage" element={<Coverage />} />
          <Route path="/alerts" element={<Alerts />} />
          <Route path="/annotations" element={<Annotations />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/leads" element={<LeadsDashboard />}>
            <Route index element={<LeadsRunsList />} />
            <Route path="b2b" element={<LeadsB2BList />} />
            <Route path="b2c" element={<LeadsB2CList />} />
            <Route path="delta" element={<LeadsDelta />} />
            <Route path="angles" element={<LeadsAngles />} />
            <Route path="settings" element={<LeadsSettings />} />
          </Route>
          <Route path="/leads/runs/new" element={<LeadsRunNew />} />
          <Route path="/leads/b2b/:id" element={<LeadsB2BDetail />} />
          <Route path="/leads/b2c/:id" element={<LeadsB2CDetail />} />
        </Routes>
      </main>
    </div>
  );
}

export default App;
