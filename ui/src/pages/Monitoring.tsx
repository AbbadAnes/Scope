import { NavLink, Outlet } from "react-router-dom";

const tabClass = ({ isActive }: { isActive: boolean }) =>
  `tab${isActive ? " active" : ""}`;

function Monitoring() {
  return (
    <section className="panel">
      <div className="result-header">
        <h1>Monitoring</h1>
      </div>
      <p className="muted">
        Suivi des domaines explores et des publications sociales detectees.
      </p>
      <div className="tab-row">
        <NavLink className={tabClass} to="/monitoring" end>
          Search Domain
        </NavLink>
        <NavLink className={tabClass} to="/monitoring/pages-x">
          Pages X
        </NavLink>
      </div>
      <Outlet />
    </section>
  );
}

export default Monitoring;
