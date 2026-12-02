import { useState } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { errorMessage } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Form, TextField } from "../components/Form";

export function LoginPage() {
  const { user, login } = useAuth();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (user) {
    const from = (location.state as { from?: string } | null)?.from ?? "/";
    return <Navigate to={from} replace />;
  }

  const submit = async () => {
    if (!username.trim() || !password) {
      setError("نام کاربری و رمز عبور را وارد کنید.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-wrap">
      <div className="card login-card">
        <h1>ورود به سامانه</h1>
        <p>برای ادامه وارد حساب خود شوید.</p>
        <Form onSubmit={submit} submitLabel="ورود" submitting={busy} error={error}>
          <TextField label="نام کاربری" value={username} onChange={setUsername} autoComplete="username" autoFocus dir="ltr" />
          <TextField label="رمز عبور" type="password" value={password} onChange={setPassword} autoComplete="current-password" dir="ltr" />
        </Form>
      </div>
    </div>
  );
}
