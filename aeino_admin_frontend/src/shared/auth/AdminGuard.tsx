import { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { Spin } from "antd";
import { useAuth } from "./AuthProvider";

interface Props {
  children: ReactNode;
  requireSuper?: boolean;
}

export function AdminGuard({ children, requireSuper = false }: Props) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div style={{ minHeight: "100vh", display: "grid", placeItems: "center" }}>
        <Spin size="large" />
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  if (requireSuper && !user.is_super_admin) {
    return <Navigate to="/" replace />;
  }

  return <>{children}</>;
}
