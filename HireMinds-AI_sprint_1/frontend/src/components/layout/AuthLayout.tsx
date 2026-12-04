import type { ReactNode } from 'react';
import { ArrowLeft, ArrowUpRight, ClipboardCheck, FileText, MessagesSquare } from 'lucide-react';
import { Link } from 'react-router-dom';
import './auth.css';

interface AuthLayoutProps {
  mode: 'sign-in' | 'sign-up';
  title: string;
  description: string;
  children: ReactNode;
}

export function AuthLayout({ mode, title, description, children }: AuthLayoutProps) {
  const signingIn = mode === 'sign-in';

  return (
    <div className="auth-shell">
      <div className="auth-workspace">
        <header className="auth-nav">
          <Link to="/" className="auth-brand">
            <img src="/favicon.svg" alt="" width="34" height="34" />
            <span>HireMinds <strong>AI</strong></span>
          </Link>
          <Link to="/" className="auth-home"><ArrowLeft size={15} /> Back to home</Link>
        </header>

        <main className="auth-content" aria-labelledby="auth-page-title">
          <nav className="auth-switch" aria-label="Account access">
            <Link to="/login" aria-current={signingIn ? 'page' : undefined}>Sign in</Link>
            <Link to="/register" aria-current={signingIn ? undefined : 'page'}>Sign up</Link>
          </nav>
          <div className="auth-heading">
            <h1 id="auth-page-title">{title}</h1>
            <p>{description}</p>
          </div>
          {children}
        </main>
      </div>

      <aside className="auth-story" aria-labelledby="auth-story-title">
        <div className="auth-story-content">
          <h2 id="auth-story-title">Find your next role.<br />Build your next team.</h2>
          <p>From the first résumé to the final interview, see what matters at every step.</p>
          <div className="auth-story-stack">
            <div><span><FileText size={19} /></span> Résumé matching</div>
            <div><span><MessagesSquare size={19} /></span> Interview practice</div>
            <div><span><ClipboardCheck size={19} /></span> Technical assessments</div>
          </div>
          <Link to="/jobs" className="auth-story-link">Explore open roles <ArrowUpRight size={17} /></Link>
        </div>
      </aside>
    </div>
  );
}
