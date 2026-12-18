import { useNavigate } from "react-router-dom";
import "../features/management-dashboard/mdash.css";
import { DashboardPage } from "../features/management-dashboard/pages/DashboardPage";

export function ManagementDashboardPage() {
  const navigate = useNavigate();
  return (
    <div className="mdash">
      <DashboardPage
        onNavigate={(p) => {
          if (p === "orders") navigate("/orders");
          if (p === "inventory") navigate("/inventory");
        }}
      />
    </div>
  );
}
