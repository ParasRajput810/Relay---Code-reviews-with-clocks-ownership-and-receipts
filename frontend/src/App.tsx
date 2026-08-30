import { Navigate, Route, Routes } from 'react-router-dom';
import { Shell } from './components/Shell';
import { useSession } from './lib/queries';
import Login from './pages/Login';
import MyDashboard from './pages/MyDashboard';
import MyStories from './pages/MyStories';
import MyWork from './pages/MyWork';
import Leaderboard from './pages/Leaderboard';
import SprintBoard from './pages/SprintBoard';
import StoryDetail from './pages/StoryDetail';
import HowPointsWork from './pages/HowPointsWork';
import SprintRecap from './pages/SprintRecap';
import Activity from './pages/Activity';
import AdminRoster from './pages/admin/Roster';
import AdminAnalytics from './pages/admin/Analytics';
import AdminEscalations from './pages/admin/Escalations';
import AdminConfig from './pages/admin/Config';
import AdminJira from './pages/admin/JiraSetup';
import AdminSprints from './pages/admin/Sprints';
import AdminPeople from './pages/admin/People';
import Escalations from './pages/Escalations';
import { Loading } from './components/Primitives';

export default function App() {
  const { data: user, isLoading, isError } = useSession();

  if (isLoading) {
    return (
      <div style={{ padding: 40, maxWidth: 900, margin: '0 auto' }}>
        <Loading rows={4} />
      </div>
    );
  }

  if (isError || !user) {
    return (
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    );
  }

  const admin = user.role === 'admin';

  return (
    <Shell user={user}>
      <Routes>
        {/* Everyone */}
        <Route path="/" element={<MyDashboard />} />
        <Route path="/my-work" element={<MyWork />} />
        <Route path="/my-stories" element={<MyStories />} />
        <Route path="/board" element={<SprintBoard />} />
        <Route path="/activity" element={<Activity />} />
        <Route path="/stories/:id" element={<StoryDetail />} />
        <Route path="/points" element={<HowPointsWork />} />
        <Route path="/escalations" element={<Escalations />} />

        {/* Admin only: standings and the sprint recap are management views */}
        {admin && <Route path="/leaderboard" element={<Leaderboard />} />}
        {admin && <Route path="/recap" element={<SprintRecap />} />}
        <Route path="/auth/complete" element={<Navigate to="/" replace />} />
        <Route path="/login" element={<Navigate to="/" replace />} />

        {admin && <Route path="/admin/roster" element={<AdminRoster />} />}
        {admin && <Route path="/admin/analytics" element={<AdminAnalytics />} />}
        {admin && <Route path="/admin/escalations" element={<AdminEscalations />} />}
        {admin && <Route path="/admin/config" element={<AdminConfig />} />}
        {admin && <Route path="/admin/jira" element={<AdminJira />} />}
        {admin && <Route path="/admin/sprints" element={<AdminSprints />} />}
        {admin && <Route path="/admin/people" element={<AdminPeople />} />}

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Shell>
  );
}