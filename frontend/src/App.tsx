import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { useAuthStore } from './store/auth';
import Login from './pages/Login';
import Dashboard from './pages/Dashboard';
import GeoMapPage from './pages/GeoMapPage';
import Articles from './pages/Articles';
import Alerts from './pages/Alerts';
import Admin from './pages/Admin';
import Analysis from './pages/Analysis';
import Hotspots from './pages/Hotspots';
import Reports from './pages/Reports';
import Events from './pages/Events';
import EventDetail from './pages/EventDetail';
import Warnings from './pages/Warnings';
import Settings from './pages/Settings';
import CrawlerJobs from './pages/CrawlerJobs';
import './index.css';

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { isAuthenticated } = useAuthStore();
  return isAuthenticated ? <>{children}</> : <Navigate to="/login" replace />;
}

function RequireAdmin({ children }: { children: React.ReactNode }) {
  const { role } = useAuthStore();
  return role === 'admin' ? <>{children}</> : <Navigate to="/" replace />;
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/" element={<RequireAuth><Dashboard /></RequireAuth>} />
        <Route path="/map" element={<RequireAuth><GeoMapPage /></RequireAuth>} />
        <Route path="/events" element={<RequireAuth><Events /></RequireAuth>} />
        <Route path="/events/:id" element={<RequireAuth><EventDetail /></RequireAuth>} />
        <Route path="/warnings" element={<RequireAuth><Warnings /></RequireAuth>} />
        <Route path="/analysis" element={<RequireAuth><Analysis /></RequireAuth>} />
        <Route path="/hotspots" element={<RequireAuth><Hotspots /></RequireAuth>} />
        <Route path="/articles" element={<RequireAuth><Articles /></RequireAuth>} />
        <Route path="/alerts" element={<RequireAuth><Alerts /></RequireAuth>} />
        <Route path="/reports" element={<RequireAuth><Reports /></RequireAuth>} />
        <Route path="/crawler-jobs" element={<RequireAuth><RequireAdmin><CrawlerJobs /></RequireAdmin></RequireAuth>} />
        <Route path="/admin" element={<RequireAuth><RequireAdmin><Admin /></RequireAdmin></RequireAuth>} />
        <Route path="/settings" element={<RequireAuth><RequireAdmin><Settings /></RequireAdmin></RequireAuth>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
