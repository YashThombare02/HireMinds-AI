import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { RoleRoute } from './components/guards/RoleRoute';
import { protectedRoutes } from './routes';

// Common pages
import { LandingPage } from './pages/common/LandingPage';
import { LoginPage } from './pages/common/LoginPage';
import { RegisterPage } from './pages/common/RegisterPage';
import { NotFoundPage } from './pages/common/NotFoundPage';

// Public job pages (also reachable without login)
import { JobBrowsePage } from './pages/candidate/JobBrowsePage';
import { JobDetailPage } from './pages/candidate/JobDetailPage';

function DashboardRedirect() {
  const { user, isAuthenticated, loading } = useAuth();

  if (loading) {
    return null;
  }

  if (!isAuthenticated || !user) {
    return <Navigate to="/login" replace />;
  }

  if (user.role === 'recruiter' || user.role === 'admin') {
    return <Navigate to="/recruiter/dashboard" replace />;
  }

  return <Navigate to="/candidate/dashboard" replace />;
}

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          {/* Convenient Aliases & Redirects */}
          <Route path="/dashboard" element={<DashboardRedirect />} />
          <Route path="/recruiter" element={<Navigate to="/recruiter/dashboard" replace />} />
          <Route path="/recruiter-dashboard" element={<Navigate to="/recruiter/dashboard" replace />} />
          <Route path="/candidate" element={<Navigate to="/candidate/dashboard" replace />} />
          <Route path="/candidate-dashboard" element={<Navigate to="/candidate/dashboard" replace />} />

          {/* Public Routes */}
          <Route path="/" element={<LandingPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/jobs" element={<JobBrowsePage />} />
          <Route path="/jobs/:jobId" element={<JobDetailPage />} />

          {/* Role-protected routes: each lane owns its list in src/routes/ */}
          {protectedRoutes.map((route) => (
            <Route
              key={route.path}
              path={route.path}
              element={<RoleRoute allowedRoles={route.roles}>{route.element}</RoleRoute>}
            />
          ))}

          {/* Fallback 404 Route */}
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
