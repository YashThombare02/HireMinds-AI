import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { UserRole } from '../../types';
import { AuthLayout } from '../../components/layout/AuthLayout';
import { AuthPasswordInput } from '../../components/ui/AuthPasswordInput';
import { Button } from '../../components/ui/Button';
import { Input } from '../../components/ui/Input';
import { Alert } from '../../components/ui/Alert';
import { ArrowRight, Briefcase, UserRound } from 'lucide-react';
import { getErrorMessage } from '../../services/api';

export const RegisterPage: React.FC = () => {
  const { register } = useAuth();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<UserRole>('candidate');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!fullName || !email || !password) {
      setError('Please fill in all required fields.');
      return;
    }

    if (password.length < 8) {
      setError('Password must be at least 8 characters long.');
      return;
    }

    setLoading(true);
    try {
      const user = await register(email, password, fullName, role);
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
    <AuthLayout mode="sign-up" title="Create your account" description="Choose how you’ll use HireMinds AI.">
      {error && <Alert type="error" className="mb-4" onClose={() => setError(null)}>{error}</Alert>}

      <form onSubmit={handleSubmit} className="auth-form">
        <fieldset className="auth-role">
          <legend>Account type</legend>
          <div className="auth-options">
            <label>
              <UserRound size={19} aria-hidden="true" />
              <span><strong>Candidate</strong><small>Find jobs and prepare for interviews</small></span>
              <input type="radio" name="role" value="candidate" checked={role === 'candidate'} onChange={() => setRole('candidate')} />
            </label>
            <label>
              <Briefcase size={19} aria-hidden="true" />
              <span><strong>Recruiter</strong><small>Post jobs and review applicants</small></span>
              <input type="radio" name="role" value="recruiter" checked={role === 'recruiter'} onChange={() => setRole('recruiter')} />
            </label>
          </div>
        </fieldset>
        <Input
          type="text"
          autoComplete="name"
          label="Full name"
          placeholder="Alex Morgan"
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          required
        />
        <Input
          type="email"
          autoComplete="email"
          label="Email address"
          placeholder="alex@example.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
        <AuthPasswordInput
          autoComplete="new-password"
          label="Password"
          placeholder="At least 8 characters"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
        <Button type="submit" className="auth-submit" isLoading={loading} rightIcon={<ArrowRight size={17} />}>
          Create account
        </Button>
      </form>
    </AuthLayout>
  );
};
