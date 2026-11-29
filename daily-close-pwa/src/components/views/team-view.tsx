'use client'

import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck, UserPlus, Users } from 'lucide-react'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { Button } from '@/components/ui/button'
import { EmptyState, ErrorState, LoadingState, Modal, PageIntro, Panel, StatusChip } from '@/components/shared'
import { apiRequest, asArray, readText } from '@/lib/api'
import { t, type Language } from '@/lib/i18n'

const memberSchema = z.object({ displayName: z.string().min(2), identifier: z.string().min(3), password: z.string().min(8), role: z.enum(['manager', 'cashier', 'storekeeper', 'warehouse_manager', 'accountant']) })
type MemberValues = z.infer<typeof memberSchema>

export function TeamView({ language, isOwner }: { language: Language; isOwner: boolean }) {
  const queryClient = useQueryClient()
  const team = useQuery({ queryKey: ['team-members'], queryFn: () => apiRequest('/api/v1/team/members'), enabled: isOwner, retry: false })
  const [open, setOpen] = useState(false)
  const createMember = useMutation({
    mutationFn: (values: MemberValues) => apiRequest('/api/v1/team/members', { method: 'POST', body: JSON.stringify({ displayName: values.displayName.trim(), identifier: values.identifier.trim(), password: values.password, role: values.role }) }),
    onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ['team-members'] }); setOpen(false) },
  })
  const toggleActive = useMutation({
    mutationFn: ({ id, isActive }: { id: string; isActive: boolean }) => apiRequest(`/api/v1/team/members/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify({ isActive }) }),
    onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ['team-members'] }) },
  })

  if (!isOwner) return <div className="view-stack"><PageIntro title={t('team', language)} /><Panel><EmptyState title={t('noPermission', language)} /></Panel></div>
  if (team.isPending) return <LoadingState label="Loading team access…" />
  if (team.isError) return <><PageIntro title={t('team', language)} /><ErrorState error={team.error} onRetry={() => void team.refetch()} /></>

  const members = asArray(team.data, 'members', 'team', 'users', 'items')
  return (
    <div className="view-stack">
      <PageIntro title={t('team', language)} description="Manage who can use your shop workspace and what they can access." action={<Button onClick={() => setOpen(true)}><UserPlus data-icon="inline-start" />{t('addMember', language)}</Button>} />
      <Panel className="team-access-card"><span className="team-shield"><ShieldCheck /></span><div><strong>Role-based access is enforced by the server</strong><p>Cashiers do not see wholesale costs, profit margins, or void actions. Every role is checked again by the API.</p></div><StatusChip tone="good">Owner view</StatusChip></Panel>
      <Panel className="table-panel">
        {members.length ? <div className="table-wrap"><table className="data-table"><thead><tr><th>{t('staffName', language)}</th><th>{t('identifier', language)}</th><th>{t('role', language)}</th><th>Status</th><th aria-label="Actions" /></tr></thead><tbody>{members.map((item, index) => {
          const row = item && typeof item === 'object' ? item as Record<string, unknown> : {}
          const id = readText(row, 'id', 'userId') ?? ''
          const role = readText(row, 'role') ?? '—'
          const active = row.isActive !== false
          return <tr key={id || String(index)}><td><div className="customer-cell"><span className="customer-initial"><Users /></span><span><strong>{readText(row, 'displayName', 'fullName', 'name') ?? '—'}</strong><small>{readText(row, 'email') ?? ''}</small></span></div></td><td>{readText(row, 'phone', 'email', 'identifier') ?? '—'}</td><td><span className="role-pill">{role.replaceAll('_', ' ')}</span></td><td><StatusChip tone={active ? 'good' : 'neutral'}>{active ? 'Active' : 'Inactive'}</StatusChip></td><td className="align-right">{id && role !== 'owner' && <Button size="sm" variant="outline" disabled={toggleActive.isPending} onClick={() => toggleActive.mutate({ id, isActive: !active })}>{active ? 'Disable' : 'Enable'}</Button>}</td></tr>
        })}</tbody></table></div> : <EmptyState title={t('noStaff', language)} description="Only the shop owner can add or change staff roles." action={<Button variant="outline" onClick={() => setOpen(true)}>{t('addMember', language)}</Button>} />}
      </Panel>
      {open && <MemberModal isSaving={createMember.isPending} error={createMember.error} language={language} onClose={() => setOpen(false)} onSave={(values) => createMember.mutate(values)} />}
    </div>
  )
}

function MemberModal({ isSaving, error, language, onClose, onSave }: { isSaving: boolean; error: unknown; language: Language; onClose: () => void; onSave: (values: MemberValues) => void }) {
  const form = useForm<MemberValues>({ resolver: zodResolver(memberSchema), defaultValues: { displayName: '', identifier: '', password: '', role: 'cashier' } })
  return <Modal title={t('addMember', language)} onClose={onClose}>
    <form className="form-stack" onSubmit={form.handleSubmit(onSave)}>
      <label className="form-field"><span>{t('staffName', language)}</span><input {...form.register('displayName')} autoFocus />{form.formState.errors.displayName && <small>Enter a full name.</small>}</label>
      <label className="form-field"><span>{t('identifier', language)}</span><input {...form.register('identifier')} />{form.formState.errors.identifier && <small>Enter a phone number or email.</small>}</label>
      <label className="form-field"><span>Temporary password</span><input type="password" autoComplete="new-password" {...form.register('password')} />{form.formState.errors.password && <small>Use at least 8 characters.</small>}</label>
      <label className="form-field"><span>{t('role', language)}</span><select {...form.register('role')}><option value="cashier">Cashier</option><option value="storekeeper">Storekeeper</option><option value="warehouse_manager">Warehouse manager</option><option value="accountant">Accountant</option><option value="manager">Manager</option></select></label>
      {error != null && <p className="form-error" role="alert">{(error as Error).message}</p>}
      <div className="modal-actions"><Button type="button" variant="outline" onClick={onClose}>{t('cancel', language)}</Button><Button type="submit" disabled={isSaving}>{isSaving ? 'Adding…' : t('addMember', language)}</Button></div>
    </form>
  </Modal>
}
