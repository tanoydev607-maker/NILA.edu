import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Shield } from 'lucide-react';
import { apiRequest } from '../api/client';
import { ColumnDef, DataTable } from '../components/DataTable';
import { Badge, Card, useToast } from '../components/ui';

interface AdminUser {
  id: number;
  email: string;
  name: string;
  role: 'admin' | 'instructor' | 'student';
  failed_logins: number;
}

interface AuditEntry {
  id: number;
  actor_email: string | null;
  action: string;
  entity: string;
  entity_id: string;
  at: string;
}

export function AdminPage() {
  const qc = useQueryClient();
  const { notify } = useToast();

  const usersQuery = useQuery({
    queryKey: ['admin-users'],
    queryFn: () => apiRequest<{ items: AdminUser[] }>('/api/admin/users?limit=100'),
  });

  const logsQuery = useQuery({
    queryKey: ['admin-audit'],
    queryFn: () => apiRequest<{ items: AuditEntry[] }>('/api/admin/audit-logs?limit=100'),
  });

  const roleMutation = useMutation({
    mutationFn: ({ userId, role }: { userId: number; role: string }) =>
      apiRequest(`/api/admin/users/${userId}/role`, {
        method: 'PATCH',
        body: JSON.stringify({ role }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['admin-users'] });
      void qc.invalidateQueries({ queryKey: ['admin-audit'] });
      notify('User role updated (audit logged).', 'success');
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Role update failed', 'error'),
  });

  const userCols: ColumnDef<AdminUser>[] = [
    {
      key: 'name',
      header: 'User',
      sortValue: (u) => u.name,
      render: (u) => (
        <div>
          <div className="font-semibold">{u.name}</div>
          <div className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">{u.email}</div>
        </div>
      ),
    },
    {
      key: 'role',
      header: 'Role',
      sortValue: (u) => u.role,
      render: (u) => (
        <select
          aria-label={`Role for ${u.email}`}
          value={u.role}
          onChange={(e) => roleMutation.mutate({ userId: u.id, role: e.target.value })}
          className="rounded-lg border border-black/15 bg-white px-2.5 py-1 text-xs dark:border-white/15 dark:bg-[#2f2f2f]"
        >
          <option value="student">student</option>
          <option value="instructor">instructor</option>
          <option value="admin">admin</option>
        </select>
      ),
    },
    {
      key: 'failed',
      header: 'Failed Logins',
      sortValue: (u) => u.failed_logins,
      render: (u) => <Badge tone={u.failed_logins > 0 ? 'amber' : 'slate'}>{u.failed_logins}</Badge>,
    },
  ];

  const logCols: ColumnDef<AuditEntry>[] = [
    {
      key: 'action',
      header: 'Action',
      sortValue: (l) => l.action,
      render: (l) => <Badge tone="slate">{l.action}</Badge>,
    },
    {
      key: 'actor',
      header: 'Actor',
      sortValue: (l) => l.actor_email || '',
      render: (l) => <span className="text-xs">{l.actor_email || 'system'}</span>,
    },
    {
      key: 'entity',
      header: 'Target',
      render: (l) => (
        <span className="font-mono text-xs">
          {l.entity}#{l.entity_id}
        </span>
      ),
    },
    {
      key: 'at',
      header: 'Timestamp',
      sortValue: (l) => l.at,
      render: (l) => <span className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">{new Date(l.at).toLocaleString()}</span>,
    },
  ];

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold">
          <Shield className="h-5 w-5 text-[#10a37f]" />
          Administration &amp; Audit Log
        </h1>
        <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
          Manage user roles and inspect security, override, and fault-injection audit events.
        </p>
      </div>

      <Card className="space-y-3">
        <h2 className="text-base font-semibold">Users</h2>
        <DataTable
          rows={usersQuery.data?.items || []}
          columns={userCols}
          rowKey={(u) => u.id}
          searchPlaceholder="Search users..."
          searchText={(u) => `${u.name} ${u.email} ${u.role}`}
        />
      </Card>

      <Card className="space-y-3">
        <h2 className="text-base font-semibold">Audit Trail</h2>
        <DataTable
          rows={logsQuery.data?.items || []}
          columns={logCols}
          rowKey={(l) => l.id}
          searchPlaceholder="Filter audit events..."
          searchText={(l) => `${l.action} ${l.actor_email || ''} ${l.entity}`}
        />
      </Card>
    </div>
  );
}
