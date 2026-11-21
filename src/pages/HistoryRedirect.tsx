import { Navigate, useParams } from 'react-router-dom';
import { resultRoute } from '@/services/scanHistory';
import { SystemStorage } from '@/services/storage';

/** Old /app/history/<id> links open the scan's own result page. */
export default function HistoryRedirect() {
  const { id = '' } = useParams<{ id: string }>();
  const type = SystemStorage.getScanById(id)?.type;
  return <Navigate to={type ? resultRoute(type, id) : '/app/history'} replace />;
}
