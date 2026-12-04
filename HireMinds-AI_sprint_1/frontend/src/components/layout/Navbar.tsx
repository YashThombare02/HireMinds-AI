import React, { useState } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { Button } from '../ui/Button';
import { Badge } from '../ui/Badge';
import { Bell, Briefcase, LogOut, Menu, UserRound, X } from 'lucide-react';
import { getNavItems } from '../../nav';
import { NotificationBell } from '../pipeline/NotificationBell';

// These links begin a new group in the ordered navigation for their role.
const sectionStarts = new Set([
  '/candidate/resumes',
  '/candidate/interviews',
  '/recruiter/jobs',
  '/recruiter/assessments',
]);

export const Navbar: React.FC = () => {
  const { user, isAuthenticated, isCandidate, isRecruiter, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  const ProfileIcon = isRecruiter ? Briefcase : UserRound;
  const avatar = (
    <span className={`grid size-9 shrink-0 place-items-center rounded-full ring-1 ring-inset ${
      isRecruiter ? 'bg-cyan-50 text-cyan-800 ring-cyan-200' : 'bg-indigo-50 text-indigo-700 ring-indigo-200'
    }`} aria-hidden="true">
      <ProfileIcon size={17} />
    </span>
  );

  const isActive = (path: string) => location.pathname === path;

  // Links come from src/nav/*, one file per lane, so lanes never edit this file.
  const candidateItems = isCandidate ? getNavItems('candidate') : [];
  const recruiterItems = isRecruiter ? getNavItems('recruiter') : [];

  const renderDesktopLinks = (items: ReturnType<typeof getNavItems>) =>
    items.filter(({ to }) => to !== '/settings/notifications').map(({ to, label, icon: Icon }) => (
      <React.Fragment key={to}>
        {sectionStarts.has(to) && (
          <span aria-hidden="true" className="mx-1 h-5 w-px shrink-0 bg-slate-400/60" />
        )}
        <Link
          to={to}
          className={`px-2 py-2 whitespace-nowrap rounded-lg text-sm font-medium transition-colors ${
            isActive(to)
              ? 'bg-indigo-600/10 text-indigo-700 border border-indigo-500/20'
              : 'text-slate-700 hover:text-slate-950 hover:bg-slate-100'
          }`}
        >
          <span className="flex items-center gap-1.5">
            <Icon className="w-3.5 h-3.5" /> {label}
          </span>
        </Link>
      </React.Fragment>
    ));

  const renderMobileLinks = (items: ReturnType<typeof getNavItems>) =>
    items
      .filter((item) => item.mobile !== false)
      .map(({ to, label }) => (
        <Link
          key={to}
          to={to}
          onClick={() => setMobileMenuOpen(false)}
          className={`block px-3 py-2 text-xs font-medium text-slate-700 hover:text-slate-950 hover:bg-slate-100 ${sectionStarts.has(to) ? 'mt-2 border-t border-slate-300/70 pt-3' : 'rounded-lg'}`}
        >
          {label}
        </Link>
      ));

  return (
    <header className="sticky top-3 z-40 mx-auto mt-3 w-[calc(100%_-_1.5rem)] max-w-7xl rounded-full navbar-glass sm:top-4 sm:mt-4 sm:w-[calc(100%_-_2rem)]">
      <div className="flex min-h-16 items-center justify-between gap-3 px-4 sm:px-6">
        {/* Brand */}
        <Link to="/" className="flex items-center gap-2.5 shrink-0 xl:border-r xl:border-slate-400/60 xl:pr-4">
          <img src="/favicon.svg" alt="" className="size-9 shrink-0" width="36" height="36" />
          <span className="whitespace-nowrap text-base font-semibold tracking-tight text-slate-950">
            HireMinds <span className="text-indigo-700">AI</span>
          </span>
        </Link>

        {/* Desktop Navigation Links */}
        <nav className="hidden xl:flex flex-nowrap justify-center items-center gap-1" aria-label="Main navigation">
          {isAuthenticated ? (
            <>
              {isCandidate && <>{renderDesktopLinks(candidateItems)}</>}
              {isRecruiter && <>{renderDesktopLinks(recruiterItems)}</>}
            </>
          ) : (
            <>
              <Link
                to="/jobs"
                className="px-3 py-2 rounded-lg text-sm font-medium text-slate-700 hover:text-slate-950 hover:bg-slate-100 transition-colors"
              >
                Browse Jobs
              </Link>
            </>
          )}
        </nav>

        {/* User profile / Auth buttons */}
        <div className="hidden xl:flex shrink-0 items-center gap-2">
          {isAuthenticated && user ? (
            <div className="flex items-center gap-2.5 pl-4 border-l border-slate-400/60">
              <NotificationBell />
              <div className="flex items-center gap-2">
                {avatar}
                <div className="min-w-0">
                  <div className="max-w-24 truncate text-sm font-semibold text-slate-900" title={user.full_name}>
                    {user.full_name}
                  </div>
                  <div className="capitalize text-xs text-slate-600">{user.role}</div>
                </div>
              </div>
              <Button
                variant="ghost"
                size="sm"
                onClick={handleLogout}
                className="text-slate-600 hover:text-rose-700"
                title="Log out"
              >
                <LogOut className="w-4 h-4" />
              </Button>
            </div>
          ) : (
            <div className="flex items-center gap-2">
              <Button variant="ghost" size="sm" onClick={() => navigate('/login')}>
                Sign In
              </Button>
              <Button variant="primary" size="sm" onClick={() => navigate('/register')}>
                Get Started
              </Button>
            </div>
          )}
        </div>

        {/* Mobile menu trigger */}
        <div className="xl:hidden flex items-center">
          <button
            onClick={() => setMobileMenuOpen((open) => !open)}
            aria-expanded={mobileMenuOpen}
            aria-controls={mobileMenuOpen ? 'mobile-navigation' : undefined}
            aria-label={mobileMenuOpen ? 'Close menu' : 'Open menu'}
            className="text-slate-600 hover:text-slate-950 p-2 rounded-lg hover:bg-slate-100"
          >
            {mobileMenuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
          </button>
        </div>
      </div>

      {/* Mobile Drawer */}
      {mobileMenuOpen && (
        <div
          id="mobile-navigation"
          className="absolute inset-x-0 top-full mt-2 max-h-[calc(100dvh_-_6rem)] space-y-3 overflow-y-auto rounded-3xl border border-slate-200 bg-white px-4 py-4 shadow-lg xl:hidden"
        >
          {isAuthenticated && user ? (
            <>
              <div className="flex items-center justify-between pb-3 border-b border-slate-200">
                <div className="flex min-w-0 items-center gap-2">
                  {avatar}
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-slate-950">{user.full_name}</p>
                    <p className="truncate text-xs text-slate-600">{user.email}</p>
                  </div>
                </div>
                <Badge variant={isCandidate ? 'purple' : isRecruiter ? 'cyan' : 'warning'}>
                  {user.role}
                </Badge>
              </div>

              {isCandidate && <div className="space-y-1">{renderMobileLinks(candidateItems)}</div>}

              {isRecruiter && <div className="space-y-1">{renderMobileLinks(recruiterItems)}</div>}

              <Link
                to="/settings/notifications"
                onClick={() => setMobileMenuOpen(false)}
                className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm text-slate-700 hover:bg-slate-100"
              >
                <Bell size={16} aria-hidden="true" />
                Notification settings
              </Link>

              <Button
                variant="danger"
                size="sm"
                className="w-full mt-2"
                onClick={() => {
                  setMobileMenuOpen(false);
                  handleLogout();
                }}
              >
                Sign Out
              </Button>
            </>
          ) : (
            <div className="space-y-2 pt-2">
              <Link
                to="/jobs"
                onClick={() => setMobileMenuOpen(false)}
                className="block px-3 py-2 text-xs font-medium text-slate-700 hover:text-slate-950 rounded-lg hover:bg-slate-100 border border-slate-200 text-center"
              >
                Browse All Open Jobs
              </Link>
              <div className="grid grid-cols-2 gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    setMobileMenuOpen(false);
                    navigate('/login');
                  }}
                >
                  Sign In
                </Button>
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => {
                    setMobileMenuOpen(false);
                    navigate('/register');
                  }}
                >
                  Get Started
                </Button>
              </div>
            </div>
          )}
        </div>
      )}
    </header>
  );
};
