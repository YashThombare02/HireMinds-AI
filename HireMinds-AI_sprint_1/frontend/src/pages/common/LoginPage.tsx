import React, { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { AuthLayout } from '../../components/layout/AuthLayout';
import { AuthPasswordInput } from '../../components/ui/AuthPasswordInput';
import { Button } from '../../components/ui/Button';
import { Input } from '../../components/ui/Input';
import { Alert } from '../../components/ui/Alert';
import { ArrowRight, Briefcase, UserRound } from 'lucide-react';
import { getErrorMessage } from '../../services/api';

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isExpired = searchParams.get('expired') === 'true';

  const fillCredentials = (userEmail: string, userPass: string) => {
    setEmail(userEmail);
    setPassword(userPass);
    setError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!email || !password) {
      setError('Please provide both email and password.');
      return;
    }

    setLoading(true);
    try {
      const user = await login(email, password);
      if (user.role === 'recruiter') {
        navigate('/recruiter/dashboard');
      } else {
        navigate('/candidate/dashboard');
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout mode="sign-in" title="Welcome back" description="Sign in to pick up where you left off.">
      {isExpired && (
        <Alert type="warning" className="mb-4">
          Your previous session has expired. Please sign in again.
        </Alert>
      )}
      {error && <Alert type="error" className="mb-4" onClose={() => setError(null)}>{error}</Alert>}

      <form onSubmit={handleSubmit} className="auth-form">
        <Input
          type="email"
          autoComplete="email"
          label="Email address"
          placeholder="you@example.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
        <AuthPasswordInput
          autoComplete="current-password"
          label="Password"
          placeholder="Enter your password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
        <Button type="submit" className="auth-submit" isLoading={loading} rightIcon={<ArrowRight size={17} />}>
          Sign in
        </Button>
      </form>

      <section className="auth-demo" aria-labelledby="demo-title">
        <h2 id="demo-title">Try a demo account</h2>
        <div className="auth-options">
          <button type="button" onClick={() => fillCredentials('candidate@hireminds.com', 'Password123!')}><UserRound size={16} /> Candidate</button>
          <button type="button" onClick={() => fillCredentials('lekhitzambre999@gmail.com', 'Password123!')}><Briefcase size={16} /> Recruiter</button>
        </div>
      </section>
    </AuthLayout>
  );
};
