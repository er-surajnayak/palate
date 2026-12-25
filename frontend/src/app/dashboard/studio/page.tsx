'use client';

import React, { useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Button,
  InlineLoading,
  InlineNotification,
  Select,
  SelectItem,
  SkeletonText,
  Stack,
  Tag,
  TextArea,
  Tile,
} from '@carbon/react';
import {
  Add,
  Attachment,
  Camera,
  Checkmark,
  Close,
  Edit,
  Launch,
  Reset,
  SendFilled,
  TrashCan,
} from '@carbon/icons-react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  VoiceDictationButton,
  useAudioInputDevices,
  type VoiceDictationState,
} from '@/components/VoiceDictationButton';
import {
  ApiError,
  apiFetch,
  type StudioApplyResponse,
  type StudioIngestResponse,
  type StudioSessionResponse,
} from '@/lib/api-client';

const SUGGESTED_PROMPTS = [
  'Create a South Indian breakfast menu with Masala Dosa ₹90 and Idli Sambar ₹60',
  'Increase all pizza prices by 10%',
  'Mark all chicken dishes unavailable today',
  'Create a breakfast combo with Idli, Vada and Filter Coffee for ₹140',
  'Add three vegetarian starters under ₹150',
];

export default function AiMenuStudioPage() {
  const queryClient = useQueryClient();
  const { activeRestaurant, activeMenu, canManageMenus, refreshWorkspaces } = useAuth();
  const { notify } = useToast();
  const restId = activeRestaurant?.id;

  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);
  const [composer, setComposer] = useState('');
  const [dictationLang, setDictationLang] = useState('en');
  const [dictationState, setDictationState] = useState<VoiceDictationState>('idle');
  const {
    devices: micDevices,
    selectedDeviceId: selectedMicId,
    setSelectedDeviceId: setSelectedMicId,
    refreshDevices: refreshMicDevices,
  } = useAudioInputDevices();
  const isDictating =
    dictationState === 'initializing' ||
    dictationState === 'ready' ||
    dictationState === 'recording' ||
    dictationState === 'processing';
  const [ingestMode, setIngestMode] = useState<'merge_update' | 'create_new' | 'full_replacement'>('merge_update');
  const [busyAction, setBusyAction] = useState<'sending' | 'applying' | 'uploading' | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const cameraInputRef = useRef<HTMLInputElement | null>(null);

  const sessionsQuery = useQuery({
    queryKey: ['studio-sessions', restId],
    enabled: Boolean(restId && canManageMenus),
    queryFn: ({ signal }) =>
      apiFetch<StudioSessionResponse[]>(`/api/v1/restaurants/${restId}/studio/sessions`, { signal }),
  });

  const sessions = useMemo(() => sessionsQuery.data ?? [], [sessionsQuery.data]);
  const activeSession = useMemo(() => {
    if (selectedSessionId) {
      return sessions.find((s) => s.id === selectedSessionId) ?? sessions[0] ?? null;
    }
    return sessions[0] ?? null;
  }, [sessions, selectedSessionId]);

  const embeddingStatusQuery = useQuery({
    queryKey: ['embedding-status', restId, activeMenu?.id],
    enabled: Boolean(restId && activeMenu?.id && activeMenu?.current_published_revision_id),
    queryFn: ({ signal }) =>
      apiFetch<{
        total_eligible: number;
        valid_embeddings: number;
        pending_jobs: number;
      }>(`/api/v1/restaurants/${restId}/menus/${activeMenu?.id}/embedding-status`, { signal }),
  });

  const ensureSession = async (): Promise<StudioSessionResponse> => {
    if (activeSession) return activeSession;
    const created = await apiFetch<StudioSessionResponse>(
      `/api/v1/restaurants/${restId}/studio/sessions`,
      {
        method: 'POST',
        body: JSON.stringify({ menu_id: activeMenu?.id ?? null }),
      }
    );
    setSelectedSessionId(created.id);
    await queryClient.invalidateQueries({ queryKey: ['studio-sessions', restId] });
    return created;
  };

  const handleCreateSession = async () => {
    if (!restId) return;
    try {
      const created = await apiFetch<StudioSessionResponse>(
        `/api/v1/restaurants/${restId}/studio/sessions`,
        {
          method: 'POST',
          body: JSON.stringify({ menu_id: activeMenu?.id ?? null }),
        }
      );
      setSelectedSessionId(created.id);
      await queryClient.invalidateQueries({ queryKey: ['studio-sessions', restId] });
    } catch (err) {
      notify('error', 'Could not create Studio session', err instanceof ApiError ? err.message : undefined);
    }
  };

  const handleArchiveSession = async (sessionId: string) => {
    if (!restId) return;
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/studio/sessions/${sessionId}`, {
        method: 'DELETE',
      });
      if (selectedSessionId === sessionId) setSelectedSessionId(null);
      await queryClient.invalidateQueries({ queryKey: ['studio-sessions', restId] });
      notify('success', 'Studio session cleared');
    } catch (err) {
      notify('error', 'Failed to reset session', err instanceof ApiError ? err.message : undefined);
    }
  };

  const handleSend = async (overrideText?: string) => {
    const text = (overrideText ?? composer).trim();
    if (!restId || !text || busyAction) return;
    setBusyAction('sending');
    try {
      const sess = await ensureSession();
      const updated = await apiFetch<StudioSessionResponse>(
        `/api/v1/restaurants/${restId}/studio/sessions/${sess.id}/messages`,
        {
          method: 'POST',
          body: JSON.stringify({ message: text, menu_id: activeMenu?.id ?? sess.menu_id ?? null }),
        }
      );
      if (!overrideText) setComposer('');
      setSelectedSessionId(updated.id);
      queryClient.setQueryData<StudioSessionResponse[]>(['studio-sessions', restId], (old = []) => {
        const filtered = old.filter((s) => s.id !== updated.id);
        return [updated, ...filtered];
      });
    } catch (err) {
      notify('error', 'AI Studio request failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyAction(null);
    }
  };

  const handleApplyProposal = async (proposalId: string) => {
    if (!restId || !activeSession) return;
    setBusyAction('applying');
    try {
      const res = await apiFetch<StudioApplyResponse>(
        `/api/v1/restaurants/${restId}/studio/sessions/${activeSession.id}/proposals/${proposalId}/apply`,
        { method: 'POST' }
      );
      queryClient.setQueryData<StudioSessionResponse[]>(['studio-sessions', restId], (old = []) =>
        old.map((s) => (s.id === res.session.id ? res.session : s))
      );
      await refreshWorkspaces();
      queryClient.invalidateQueries({ queryKey: ['menu-draft', restId] });
      notify('success', `Draft Revision #${res.new_revision_number} updated`);
    } catch (err) {
      notify('error', 'Could not apply changes', err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyAction(null);
    }
  };

  const handleRejectProposal = async (proposalId: string) => {
    if (!restId || !activeSession) return;
    setBusyAction('applying');
    try {
      const updated = await apiFetch<StudioSessionResponse>(
        `/api/v1/restaurants/${restId}/studio/sessions/${activeSession.id}/proposals/${proposalId}/reject`,
        { method: 'POST' }
      );
      queryClient.setQueryData<StudioSessionResponse[]>(['studio-sessions', restId], (old = []) =>
        old.map((s) => (s.id === updated.id ? updated : s))
      );
      notify('info', 'Proposal rejected; menu unchanged');
    } catch (err) {
      notify('error', 'Failed to reject proposal', err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyAction(null);
    }
  };

  const handleFilesSelected = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0 || !restId) return;
    setBusyAction('uploading');
    try {
      const sess = await ensureSession();
      const formData = new FormData();
      Array.from(fileList).forEach((f) => formData.append('files', f));
      formData.append('mode', ingestMode);
      if (composer.trim()) formData.append('instruction', composer.trim());

      const res = await apiFetch<StudioIngestResponse>(
        `/api/v1/restaurants/${restId}/studio/sessions/${sess.id}/ingest`,
        { method: 'POST', isFormData: true, body: formData }
      );
      setComposer('');
      queryClient.setQueryData<StudioSessionResponse[]>(['studio-sessions', restId], (old = []) => {
        const filtered = old.filter((s) => s.id !== res.session.id);
        return [res.session, ...filtered];
      });
      await refreshWorkspaces();
      notify('success', `Processed upload (${res.items_extracted} item(s))`);
    } catch (err) {
      notify('error', 'File upload failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyAction(null);
    }
  };

  const handleTranscript = (transcript: string) => {
    // Preserve existing typed text and NEVER auto-submit
    setComposer((prev) => {
      const trimmed = prev.trimEnd();
      return trimmed ? `${trimmed} ${transcript}` : transcript;
    });
  };

  if (!activeRestaurant) {
    return (
      <InlineNotification
        kind="info"
        lowContrast
        hideCloseButton
        title="No Restaurant Selected"
        subtitle="Create or select a restaurant first."
      />
    );
  }

  if (!canManageMenus) {
    return (
      <InlineNotification
        kind="warning"
        lowContrast
        hideCloseButton
        title="Manager Role Required"
        subtitle="Only Owners and Managers can modify menus in AI Menu Studio."
      />
    );
  }

  const embStat = embeddingStatusQuery.data;
  const embLabel = !activeMenu?.current_published_revision_id
    ? 'Draft (not published)'
    : !embStat
      ? 'Checking AI Search…'
      : embStat.pending_jobs > 0
        ? `AI Search Syncing (${embStat.valid_embeddings}/${embStat.total_eligible})`
        : embStat.total_eligible > 0 && embStat.valid_embeddings >= embStat.total_eligible
          ? `AI Search Ready (${embStat.valid_embeddings})`
          : 'AI Search Recovery Pending';

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">AI Menu Studio</h1>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            Create, edit, dictate, and import menus for {activeRestaurant.name} with verified before-and-after previews.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', alignItems: 'center' }}>
          <Tag size="sm" type={embStat?.pending_jobs ? 'warm-gray' : 'teal'}>
            {embLabel}
          </Tag>
          <Button as={Link} href="/dashboard/menu" kind="secondary" size="sm" renderIcon={Edit}>
            Manual Editor
          </Button>
          <Button as={Link} href="/dashboard/revisions" kind="ghost" size="sm" renderIcon={Launch}>
            Publish &amp; History
          </Button>
        </div>
      </div>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'minmax(220px, 260px) 1fr',
          gap: '1rem',
          alignItems: 'start',
        }}
      >
        {/* Left Session History Panel */}
        <Tile style={{ padding: '1rem' }}>
          <Stack gap={3}>
            <Button size="sm" renderIcon={Add} onClick={handleCreateSession} style={{ width: '100%' }}>
              New Studio Chat
            </Button>

            {sessionsQuery.isLoading ? (
              <SkeletonText paragraph lineCount={3} />
            ) : sessions.length === 0 ? (
              <p className="cds--type-caption-01" style={{ color: 'var(--cds-text-secondary)' }}>
                No Studio sessions yet. Send an instruction or upload a menu file to begin.
              </p>
            ) : (
              <Stack gap={2}>
                {sessions.map((s) => {
                  const isCurrent = activeSession?.id === s.id;
                  return (
                    <div
                      key={s.id}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: '0.25rem',
                        padding: '0.5rem',
                        borderRadius: '4px',
                        background: isCurrent ? 'var(--cds-layer-selected-01)' : 'transparent',
                        border: isCurrent
                          ? '1px solid var(--cds-border-interactive)'
                          : '1px solid var(--cds-border-subtle)',
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => setSelectedSessionId(s.id)}
                        style={{
                          flex: 1,
                          textAlign: 'left',
                          background: 'none',
                          border: 'none',
                          color: 'inherit',
                          cursor: 'pointer',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          whiteSpace: 'nowrap',
                          fontSize: '0.85rem',
                        }}
                      >
                        {s.title}
                      </button>
                      <Button
                        size="sm"
                        kind="ghost"
                        hasIconOnly
                        renderIcon={TrashCan}
                        iconDescription="Reset session"
                        onClick={() => handleArchiveSession(s.id)}
                      />
                    </div>
                  );
                })}
              </Stack>
            )}
          </Stack>
        </Tile>

        {/* Main Studio Workspace */}
        <Tile style={{ padding: '1.25rem', display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          {/* Messages */}
          <div style={{ minHeight: '280px', maxHeight: '520px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
            {(!activeSession || (activeSession.messages ?? []).length === 0) ? (
              <div style={{ padding: '1rem 0' }}>
                <h2 className="cds--type-productive-heading-02" style={{ marginBottom: '0.5rem' }}>
                  What would you like to update on {activeMenu?.name ?? 'your menu'}?
                </h2>
                <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)', marginBottom: '1rem' }}>
                  Type an instruction, dictate with your microphone, or attach a menu photo/PDF/CSV/Excel. Changes always preview before saving to your draft.
                </p>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                  {SUGGESTED_PROMPTS.map((p) => (
                    <Button
                      key={p}
                      size="sm"
                      kind="tertiary"
                      onClick={() => setComposer(p)}
                    >
                      {p}
                    </Button>
                  ))}
                </div>
              </div>
            ) : (
              (activeSession.messages ?? []).map((m, idx) => {
                const role = String(m.role ?? 'assistant');
                const isUser = role === 'user';
                const isSystem = role === 'system';
                return (
                  <div
                    key={idx}
                    style={{
                      alignSelf: isUser ? 'flex-end' : 'flex-start',
                      maxWidth: '85%',
                      padding: '0.75rem 1rem',
                      borderRadius: '8px',
                      background: isUser
                        ? 'var(--cds-background-brand)'
                        : isSystem
                          ? 'var(--cds-layer-accent-01)'
                          : 'var(--cds-layer-02)',
                      color: isUser ? '#fff' : 'var(--cds-text-primary)',
                      whiteSpace: 'pre-wrap',
                    }}
                  >
                    <div className="cds--type-caption-01" style={{ opacity: 0.75, marginBottom: '0.25rem' }}>
                      {isUser ? 'You' : isSystem ? 'Status' : 'AI Menu Studio'}
                    </div>
                    <div className="cds--type-body-compact-01">{String(m.text ?? '')}</div>
                  </div>
                );
              })
            )}
          </div>

          {/* Pending Before-and-After Proposal Card */}
          {activeSession?.pending_proposal && (() => {
            const prop = activeSession.pending_proposal;
            const propId = prop.proposal_id ?? '';
            return (
            <Tile
              style={{
                padding: '1rem',
                border: '2px solid var(--cds-border-interactive)',
                background: 'var(--cds-layer-02)',
              }}
            >
              <Stack gap={3}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
                  <div>
                    <Tag size="sm" type="blue">
                      Pending Draft Preview (Rev #{prop.base_revision_number})
                    </Tag>
                    <h3 className="cds--type-productive-heading-02" style={{ marginTop: '0.25rem' }}>
                      {prop.summary}
                    </h3>
                  </div>
                  <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                    <Button
                      size="sm"
                      kind="ghost"
                      renderIcon={Reset}
                      disabled={busyAction !== null}
                      onClick={() => {
                        setComposer(prop.summary ?? '');
                      }}
                    >
                      Modify
                    </Button>
                    <Button
                      size="sm"
                      kind="danger--tertiary"
                      renderIcon={Close}
                      disabled={busyAction !== null}
                      onClick={() => handleRejectProposal(propId)}
                    >
                      Reject
                    </Button>
                    <Button
                      size="sm"
                      renderIcon={Checkmark}
                      disabled={busyAction !== null}
                      onClick={() => handleApplyProposal(propId)}
                    >
                      {busyAction === 'applying' ? 'Applying…' : 'Approve & Apply'}
                    </Button>
                  </div>
                </div>

                {(prop.warnings ?? []).length > 0 && (
                  <InlineNotification
                    kind="warning"
                    lowContrast
                    hideCloseButton
                    title="Verification Notice"
                    subtitle={(prop.warnings ?? []).join(' ')}
                  />
                )}

                <div style={{ display: 'grid', gap: '0.5rem' }}>
                  {(prop.diffs ?? []).map((d, idx) => (
                    <div
                      key={`${d.item_id}-${idx}`}
                      style={{
                        display: 'grid',
                        gridTemplateColumns: '1fr 1fr 1fr',
                        gap: '0.5rem',
                        padding: '0.5rem 0.75rem',
                        borderRadius: '4px',
                        border: '1px solid var(--cds-border-subtle)',
                        fontSize: '0.82rem',
                      }}
                    >
                      <div>
                        <strong>{d.item_name}</strong>{' '}
                        <Tag size="sm" type="cool-gray">
                          {d.action}
                        </Tag>
                      </div>
                      <div style={{ color: 'var(--cds-text-secondary)' }}>
                        Before: {Object.keys(d.before ?? {}).length ? JSON.stringify(d.before) : '—'}
                      </div>
                      <div>
                        After: <strong>{JSON.stringify(d.after)}</strong>
                      </div>
                    </div>
                  ))}
                </div>
              </Stack>
            </Tile>
            );
          })()}

          {/* Composer & Tools */}
          <div style={{ borderTop: '1px solid var(--cds-border-subtle)', paddingTop: '1rem' }}>
            <Stack gap={3}>
              <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap', alignItems: 'center' }}>
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept=".png,.jpg,.jpeg,.webp,.pdf,.csv,.xlsx,.json"
                  style={{ display: 'none' }}
                  onChange={(e) => {
                    handleFilesSelected(e.target.files);
                    e.target.value = '';
                  }}
                />
                <input
                  ref={cameraInputRef}
                  type="file"
                  accept="image/*"
                  capture="environment"
                  style={{ display: 'none' }}
                  onChange={(e) => {
                    handleFilesSelected(e.target.files);
                    e.target.value = '';
                  }}
                />
                <Button
                  size="sm"
                  kind="secondary"
                  renderIcon={Attachment}
                  disabled={busyAction !== null}
                  onClick={() => fileInputRef.current?.click()}
                >
                  Attach Photo / PDF / CSV
                </Button>
                <Button
                  size="sm"
                  kind="tertiary"
                  renderIcon={Camera}
                  disabled={busyAction !== null}
                  onClick={() => cameraInputRef.current?.click()}
                >
                  Camera
                </Button>
                <div style={{ width: '10.5rem' }}>
                  <Select
                    id="studio-ingest-mode"
                    labelText=""
                    aria-label="Upload mode"
                    size="sm"
                    value={ingestMode}
                    onChange={(e) =>
                      setIngestMode(e.target.value as 'merge_update' | 'create_new' | 'full_replacement')
                    }
                  >
                    <SelectItem value="merge_update" text="Mode: Merge" />
                    <SelectItem value="create_new" text="Mode: Create New" />
                    <SelectItem value="full_replacement" text="Mode: Replace All" />
                  </Select>
                </div>
                <div style={{ width: '8.5rem' }}>
                  <Select
                    id="studio-dictation-lang"
                    labelText=""
                    aria-label="Dictation language"
                    size="sm"
                    disabled={isDictating}
                    value={dictationLang}
                    onChange={(e) => setDictationLang(e.target.value)}
                  >
                    <SelectItem value="auto" text="Lang: Auto" />
                    <SelectItem value="en" text="Lang: English" />
                    <SelectItem value="hi" text="Lang: Hindi" />
                    <SelectItem value="kn" text="Lang: Kannada" />
                  </Select>
                </div>
                <div style={{ width: '11rem' }}>
                  <Select
                    id="studio-mic-device"
                    labelText=""
                    aria-label="Microphone device"
                    size="sm"
                    disabled={isDictating}
                    value={selectedMicId}
                    onChange={(e) => setSelectedMicId(e.target.value)}
                  >
                    <SelectItem value="" text="Mic: System Default" />
                    {micDevices.map((d) => (
                      <SelectItem key={d.deviceId} value={d.deviceId} text={d.label} />
                    ))}
                  </Select>
                </div>
              </div>

              <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'flex-end' }}>
                <div style={{ flex: 1 }}>
                  <TextArea
                    id="studio-composer"
                    labelText="Instruction"
                    hideLabel
                    placeholder="Tell AI Menu Studio what to create or update (or click the microphone to dictate)…"
                    rows={2}
                    value={composer}
                    onChange={(e) => setComposer(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && !isDictating) {
                        e.preventDefault();
                        handleSend();
                      }
                    }}
                  />
                </div>
                <VoiceDictationButton
                  language={dictationLang}
                  deviceId={selectedMicId || undefined}
                  disabled={busyAction !== null}
                  onStateChange={setDictationState}
                  onDeviceListRefresh={refreshMicDevices}
                  onFallbackToDefault={() => {
                    setSelectedMicId('');
                    notify('warning', 'Microphone switched', 'Selected microphone was unavailable; using system default.');
                  }}
                  onDeviceMismatch={(actualLabel) => {
                    notify(
                      'warning',
                      'Active microphone changed',
                      `Browser used "${actualLabel}" instead of the selected microphone.`
                    );
                  }}
                  onTranscript={handleTranscript}
                  onError={(msg) => notify('error', 'Dictation error', msg)}
                />
                <Button
                  renderIcon={SendFilled}
                  disabled={!composer.trim() || busyAction !== null || isDictating}
                  onClick={() => handleSend()}
                >
                  {busyAction === 'sending' ? 'Thinking…' : 'Send'}
                </Button>
              </div>
              {busyAction === 'uploading' && <InlineLoading description="Uploading and processing menu file…" />}
            </Stack>
          </div>
        </Tile>
      </div>
    </div>
  );
}
