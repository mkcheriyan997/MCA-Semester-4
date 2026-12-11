import { useState, type FormEvent, type ReactNode } from 'react'
import { Alert, Badge, Button, Card, ErrorState, Field, Loading, PageHeader, Select, Table, Td, fmtDate } from '../../components/ui'
import { useResource } from '../../hooks/useResource'
import { ApiError, get, post, upload } from '../../lib/http'
import {
  AUTHORITY_LABELS,
  LINK_STATUS_LABELS,
  pageLabel,
  type KbEvidenceResult,
  type KbJob,
  type KbPassage,
  type KbRequirement,
  type KbRequirementDetail,
  type KbSearchResult,
  type KbSourceBrief,
  type KbSourceDetail,
  type KbStatus,
  type KbVersion,
} from '../../lib/kb'
import { useSession } from '../../session'

// Knowledge-base workspace (F3). Three kinds of text are kept visibly distinct:
//   official / institution source text (verbatim, untrusted data - never instructions),
//   imported requirement statements (SA-4b baseline paraphrases, not source text),
//   engineering signals (ranking, coverage, link status - never probabilities of correctness).

const SEARCH_MODES: [string, string][] = [
  ['hybrid', 'Hybrid (keyword + semantic, RRF)'],
  ['keyword', 'Keyword (BM25)'],
  ['semantic', 'Semantic (embeddings)'],
]

export function KbTabs({ current }: { current: string }) {
  const { can } = useSession()
  const tabs: [string, string, boolean][] = [
    ['/app/kb', 'Search', true],
    ['/app/kb/sources', 'Sources', true],
    ['/app/kb/requirements', 'Requirement baseline', can('kb.requirement.read')],
    ['/app/kb/jobs', 'Ingestion', can('kb.global.manage') || can('kb.institution.manage')],
  ]
  return (
    <nav aria-label="Knowledge base" className="mb-6 flex flex-wrap gap-2 border-b border-slate-200 pb-3 text-sm">
      {tabs
        .filter(([, , show]) => show)
        .map(([href, label]) => {
          const active = href === '/app/kb' ? current === href : current.startsWith(href)
          return (
            <a
              key={href}
              href={`#${href}`}
              data-testid={`kb-tab-${label.split(' ')[0].toLowerCase()}`}
              aria-current={active ? 'page' : undefined}
              className={`rounded-md px-3 py-1.5 ${active ? 'bg-brand-50 font-medium text-brand-800' : 'text-slate-600 hover:bg-slate-100'}`}
            >
              {label}
            </a>
          )
        })}
    </nav>
  )
}

function SourceText({ p }: { p: KbPassage }) {
  const institution = p.source.institution_specific
  return (
    <figure className="rounded-md border-l-4 border-slate-300 bg-slate-50 px-4 py-3" data-testid="source-text">
      <figcaption className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
        {institution ? 'Institution document text (verbatim)' : 'Official source text (verbatim)'}
      </figcaption>
      {/* Rendered as plain text: retrieved content is untrusted data and is never interpreted as markup or instructions. */}
      <blockquote className="whitespace-pre-wrap font-serif text-[13px] leading-relaxed text-slate-900">{p.text}</blockquote>
    </figure>
  )
}

function PassageMeta({ p }: { p: KbPassage }) {
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
      {p.clause_ref && <Badge>{p.clause_ref}</Badge>}
      <span>{p.source.register_id ?? p.source.source_key}</span>
      <span>·</span>
      <span>{p.location.document_title}</span>
      <span>·</span>
      <span data-testid="passage-location">{pageLabel(p)}</span>
      <Badge tone={p.location.lifecycle_status === 'current' ? 'ok' : 'warn'}>{p.location.lifecycle_status}</Badge>
      {p.source.institution_specific && <Badge tone="warn">institution document</Badge>}
      {p.needs_manual_verification && (
        <span title={p.verification_reasons.join(', ')}>
          <Badge tone="warn">verify manually</Badge>
        </span>
      )}
      <Badge>not an active rule</Badge>
    </div>
  )
}

function EvidenceCheck({ p }: { p: KbPassage }) {
  const [quote, setQuote] = useState('')
  const [result, setResult] = useState<KbEvidenceResult | null>(null)
  const [error, setError] = useState<unknown>(null)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    try {
      setResult(
        await post<KbEvidenceResult>('/kb/evidence/verify', {
          passage_id: p.passage_id,
          quote,
          pdf_page: p.location.pdf_page_start ?? undefined,
          clause_ref: p.clause_ref ?? undefined,
        }),
      )
    } catch (err) {
      setError(err)
    }
  }
  return (
    <details className="text-sm">
      <summary className="cursor-pointer text-brand-700">Check a quotation against this passage</summary>
      <form onSubmit={submit} className="mt-2 space-y-2" data-testid="evidence-form">
        <label htmlFor={`q-${p.passage_id}`} className="block text-xs font-medium text-slate-700">
          Quoted text
        </label>
        <textarea
          id={`q-${p.passage_id}`}
          value={quote}
          onChange={(e) => setQuote(e.target.value)}
          required
          maxLength={4000}
          rows={2}
          className="block w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
        <Button type="submit" variant="secondary">
          Verify quotation
        </Button>
      </form>
      {error !== null && <ErrorState error={error} />}
      {result && (
        <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 rounded-md border border-slate-200 p-3 text-xs" data-testid="evidence-result">
          <dt className="text-slate-500">Evidence check</dt>
          <dd className="font-semibold" data-testid="evidence-check">
            {result.evidence_check}
          </dd>
          <dt className="text-slate-500">Quotation fidelity</dt>
          <dd>{result.fidelity}</dd>
          <dt className="text-slate-500">Citation validity</dt>
          <dd>{result.citation_validity}</dd>
          <dt className="text-slate-500">Stored-text integrity</dt>
          <dd>{result.integrity}</dd>
          <dt className="text-slate-500">Location</dt>
          <dd>{result.location.status}</dd>
          <dt className="text-slate-500">Interpretation</dt>
          <dd>{result.interpretation}</dd>
          <dt className="text-slate-500">Applicability</dt>
          <dd>{result.applicability}</dd>
          <dd className="col-span-2 mt-1 text-slate-600">{result.finding_status}</dd>
        </dl>
      )}
    </details>
  )
}

function PassageCard({ p, children }: { p: KbPassage; children?: ReactNode }) {
  return (
    <article className="space-y-3 rounded-lg border border-slate-200 bg-white p-4" data-testid="kb-result">
      <PassageMeta p={p} />
      {p.context && <p className="text-xs text-slate-500">Section: {p.context}</p>}
      <SourceText p={p} />
      {children}
      <div className="flex flex-wrap gap-4 text-xs">
        <a className="text-brand-700 hover:underline" href={`#/app/kb/sources/${p.source.source_id}`}>
          Source and provenance
        </a>
        <a className="text-brand-700 hover:underline" href={`#/app/kb/versions/${p.location.version_id}`}>
          All passages of this version
        </a>
        <span className="font-mono text-slate-400" title="Passage identifier and text checksum">
          {p.passage_uid.slice(0, 12)} · sha256 {p.text_sha256.slice(0, 12)}
        </span>
      </div>
      <EvidenceCheck p={p} />
    </article>
  )
}

function StatusBanner() {
  const s = useResource(() => get<KbStatus>('/kb/status'), [])
  if (s.error) return <ErrorState error={s.error} />
  if (!s.data) return <Loading />
  return (
    <div className="mb-6 space-y-3">
      {!s.data.semantic_available && (
        <Alert tone="warn" testId="semantic-unavailable">
          Semantic search is currently unavailable (the local embedding model could not be used). Keyword search still works.
        </Alert>
      )}
      <Alert tone="info" testId="coverage-limits">
        <p className="font-semibold">Known source-coverage limits</p>
        <ul className="mt-1 list-disc pl-5">
          {s.data.known_coverage_limits.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
        <p className="mt-1 text-xs">
          {s.data.passages_visible.toLocaleString()} passages from {s.data.sources_visible} registry sources are visible to you.
        </p>
      </Alert>
    </div>
  )
}

export function KnowledgeSearch({ current }: { current: string }) {
  const [query, setQuery] = useState('')
  const [mode, setMode] = useState('hybrid')
  const [lifecycle, setLifecycle] = useState('current')
  const [authority, setAuthority] = useState('')
  const [includeInstitution, setIncludeInstitution] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [result, setResult] = useState<KbSearchResult | null>(null)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      setResult(
        await post<KbSearchResult>('/kb/search', {
          query,
          mode,
          lifecycle: [lifecycle],
          authority_classes: authority ? [authority] : [],
          include_institution_content: includeInstitution,
          limit: 10,
        }),
      )
    } catch (err) {
      setResult(null)
      setError(err)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <PageHeader
        title="Knowledge base"
        subtitle="Search official guidance and permitted institution documents. Results are candidate source passages with their exact locations, not answers or ethical determinations."
      />
      <KbTabs current={current} />
      <StatusBanner />
      <Card>
        <form onSubmit={submit} className="grid gap-4 lg:grid-cols-6" data-testid="kb-search-form" role="search">
          <div className="lg:col-span-6">
            <Field label="Search the knowledge base" name="kb-query" value={query} onChange={setQuery} maxLength={500} hint="Natural-language question, term, clause number (e.g. 4.6.3), Box/Table label, or requirement ID." />
          </div>
          <div className="lg:col-span-2">
            <Select label="Retrieval mode" name="kb-mode" value={mode} onChange={setMode} options={SEARCH_MODES} />
          </div>
          <div className="lg:col-span-2">
            <Select
              label="Version status"
              name="kb-lifecycle"
              value={lifecycle}
              onChange={setLifecycle}
              options={[
                ['current', 'Current versions'],
                ['superseded', 'Superseded versions (history)'],
              ]}
            />
          </div>
          <div className="lg:col-span-2">
            <Select label="Authority class" name="kb-authority" value={authority} onChange={setAuthority} required={false} options={Object.entries(AUTHORITY_LABELS)} />
          </div>
          <label className="flex items-center gap-2 text-sm text-slate-700 lg:col-span-4">
            <input type="checkbox" checked={includeInstitution} onChange={(e) => setIncludeInstitution(e.target.checked)} />
            Include institution documents I am permitted to read
          </label>
          <div className="lg:col-span-2 lg:text-right">
            <Button type="submit" disabled={busy || !query.trim()} testId="kb-search-submit">
              {busy ? 'Searching…' : 'Search'}
            </Button>
          </div>
        </form>
      </Card>
      <div className="mt-6 space-y-4" aria-live="polite">
        {error !== null &&
          (error instanceof ApiError && error.code === 'embedding_unavailable' ? (
            <Alert tone="warn" testId="semantic-unavailable-result">
              {error.message} Switch the retrieval mode to Keyword.
            </Alert>
          ) : (
            <ErrorState error={error} />
          ))}
        {result && <SearchResults r={result} />}
      </div>
    </>
  )
}

function SearchResults({ r }: { r: KbSearchResult }) {
  const exact = r.exact_matches.filter((e) => e.match === 'clause_ref' && e.passage)
  const reqs = r.exact_matches.filter((e) => e.match === 'requirement_id')
  return (
    <>
      {r.evidence_state !== 'candidates' ? (
        <Alert tone="warn" testId="insufficient-evidence">
          <p className="font-semibold">Insufficient evidence</p>
          {r.notes.map((n) => (
            <p key={n}>{n}</p>
          ))}
        </Alert>
      ) : (
        <p className="text-xs text-slate-500" data-testid="result-disclaimer">
          {r.disclaimer} {r.score_note}
        </p>
      )}
      {exact.length > 0 && (
        <Card title="Exact reference matches">
          <div className="space-y-3" data-testid="exact-matches">
            {exact.map((e) => e.passage && <PassageCard key={`x-${e.passage.passage_id}`} p={e.passage} />)}
          </div>
        </Card>
      )}
      {reqs.length > 0 && (
        <Card title="Requirement identifiers in the query">
          <ul className="space-y-1 text-sm" data-testid="requirement-matches">
            {reqs.map((e) => (
              <li key={e.reference}>
                {e.requirement_found ? (
                  <a className="text-brand-700 hover:underline" href={`#/app/kb/requirements/${e.reference}`}>
                    {e.reference}
                  </a>
                ) : (
                  <span>{e.reference}</span>
                )}{' '}
                {e.requirement_found ? <Badge>{LINK_STATUS_LABELS[e.link_status ?? ''] ?? 'no link'}</Badge> : <Badge tone="warn">not in the baseline</Badge>}
              </li>
            ))}
          </ul>
        </Card>
      )}
      <h2 className="text-sm font-semibold text-slate-700">
        {r.items.length} candidate passage{r.items.length === 1 ? '' : 's'} · {r.mode} retrieval
      </h2>
      {r.items.map((p) => (
        <PassageCard key={p.passage_id} p={p}>
          {p.retrieval && (
            <p className="text-[11px] text-slate-500" data-testid="ranking-signals">
              Rank {p.retrieval.rank} · ranking signals: keyword rank {p.retrieval.keyword_rank ?? '—'}, semantic rank{' '}
              {p.retrieval.semantic_rank ?? '—'} (not probabilities of relevance or correctness)
            </p>
          )}
          {p.duplicates && p.duplicates.length > 0 && (
            <p className="text-[11px] text-slate-500">Identical text also in: {p.duplicates.map((d) => d.document_key).join(', ')}</p>
          )}
        </PassageCard>
      ))}
    </>
  )
}

// --- sources --------------------------------------------------------------------------------------
export function KnowledgeSources({ current }: { current: string }) {
  const [q, setQ] = useState('')
  const [applied, setApplied] = useState('')
  const [authority, setAuthority] = useState('')
  const [ingested, setIngested] = useState('')
  const r = useResource(() => {
    const params = new URLSearchParams({ limit: '200' })
    if (applied) params.set('q', applied)
    if (authority) params.set('authority_class', authority)
    if (ingested) params.set('ingested', ingested)
    return get<{ total: number; items: KbSourceBrief[] }>(`/kb/sources?${params}`)
  }, [applied, authority, ingested])
  return (
    <>
      <PageHeader title="Source catalogue" subtitle="Registry of official sources (SA-4b Source_Register) and permitted institution documents, with their recorded baseline status." />
      <KbTabs current={current} />
      <Card>
        <form
          className="mb-4 grid gap-3 md:grid-cols-4"
          onSubmit={(e) => {
            e.preventDefault()
            setApplied(q.trim())
          }}
        >
          <div className="md:col-span-2">
            <Field label="Filter by title, register ID or authority" name="src-q" value={q} onChange={setQ} required={false} />
          </div>
          <Select label="Authority class" name="src-auth" value={authority} onChange={setAuthority} required={false} options={Object.entries(AUTHORITY_LABELS)} />
          <Select
            label="Ingestion"
            name="src-ing"
            value={ingested}
            onChange={setIngested}
            required={false}
            options={[
              ['true', 'Has an ingested version'],
              ['false', 'Not ingested'],
            ]}
          />
        </form>
        {r.error ? (
          <ErrorState error={r.error} />
        ) : !r.data ? (
          <Loading />
        ) : (
          <>
            <p className="mb-2 text-xs text-slate-500">{r.data.total} sources</p>
            <Table headers={['ID', 'Title', 'Authority', 'Baseline status', 'Text']} empty={r.data.items.length === 0}>
              {r.data.items.map((s) => (
                <tr key={s.id} data-testid="source-row">
                  <Td>{s.register_id ?? <span className="font-mono text-xs">{s.source_key}</span>}</Td>
                  <Td>
                    <a className="text-brand-700 hover:underline" href={`#/app/kb/sources/${s.id}`}>
                      {s.title}
                    </a>
                    {s.institution_specific && (
                      <>
                        {' '}
                        <Badge tone="warn">institution</Badge>
                      </>
                    )}
                  </Td>
                  <Td>{AUTHORITY_LABELS[s.authority_class] ?? s.authority_class}</Td>
                  <Td>{s.baseline_status ?? <span className="text-slate-400">not recorded</span>}</Td>
                  <Td>{s.has_ingested_version ? <Badge tone="ok">ingested</Badge> : <Badge>not ingested</Badge>}</Td>
                </tr>
              ))}
            </Table>
          </>
        )}
      </Card>
    </>
  )
}

function Meta({ label, children }: { label: string; children: ReactNode }) {
  if (children === null || children === undefined || children === '') return null
  return (
    <div className="grid grid-cols-3 gap-2 py-1 text-sm">
      <dt className="text-slate-500">{label}</dt>
      <dd className="col-span-2 whitespace-pre-wrap break-words text-slate-800">{children}</dd>
    </div>
  )
}

function VersionBlock({ v }: { v: KbVersion }) {
  const cov = v.extraction?.coverage
  return (
    <div className="rounded-md border border-slate-200 p-3 text-sm" data-testid="version-block">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{v.version_label}</span>
        <Badge tone={v.lifecycle_status === 'current' ? 'ok' : 'warn'}>{v.lifecycle_status}</Badge>
        {v.historical_sha256_match === true && <Badge tone="ok">matches recorded checksum</Badge>}
        {v.historical_sha256_match === false && <Badge tone="error">differs from recorded checksum</Badge>}
      </div>
      <dl className="mt-2">
        <Meta label="SHA-256">
          <span className="font-mono text-xs">{v.sha256}</span>
        </Meta>
        <Meta label="File">
          {v.original_filename} · {(v.byte_size / 1024).toFixed(0)} KiB
        </Meta>
        <Meta label="Retrieved">{v.retrieved_at ? `${fmtDate(v.retrieved_at)} (${v.retrieval_method ?? 'unknown method'})` : v.retrieval_method}</Meta>
        <Meta label="Retrieval URL">{v.retrieval_url}</Meta>
        <Meta label="Extraction">
          {v.extraction ? `${v.extraction.extractor} ${v.extraction.extractor_version} · ${v.extraction.chunker_version} · ${fmtDate(v.extraction.finished_at)}` : 'none'}
        </Meta>
        {cov && (
          <Meta label="Coverage">
            {cov.type === 'pdf' ? `${cov.pages_with_text}/${cov.pages_total} pages with text · ` : `${cov.units_with_text} text units · `}
            {cov.passages} passages ({cov.passages_needing_manual_verification} flagged for manual verification)
          </Meta>
        )}
      </dl>
      {v.coverage_warnings.map((w) => (
        <Alert key={w} tone="warn" testId="coverage-warning">
          {w}
        </Alert>
      ))}
      <div className="mt-2 flex gap-4 text-xs">
        <a className="text-brand-700 hover:underline" href={`#/app/kb/versions/${v.id}`}>
          Browse passages
        </a>
        <a className="text-brand-700 hover:underline" href={`/api/v1/kb/versions/${v.id}/original`} data-testid="download-original">
          Download preserved original (checksum re-verified)
        </a>
      </div>
    </div>
  )
}

export function KnowledgeSource({ id, current }: { id: string; current: string }) {
  const r = useResource(() => get<KbSourceDetail>(`/kb/sources/${id}`), [id])
  return (
    <>
      <PageHeader title="Source detail" subtitle="Provenance, versions and recorded status. Registry fields are reproduced from the baseline; EthicLens does not determine applicability in F3." />
      <KbTabs current={current} />
      {r.error ? (
        <ErrorState error={r.error} />
      ) : !r.data ? (
        <Loading />
      ) : (
        <div className="space-y-4">
          <Card title={`${r.data.register_id ?? r.data.source_key} · ${r.data.title}`}>
            <dl>
              <Meta label="Issuing authority">{r.data.issuing_authority}</Meta>
              <Meta label="Authority class">{AUTHORITY_LABELS[r.data.authority_class] ?? r.data.authority_class}</Meta>
              <Meta label="Legal / advisory status">{r.data.authority_text}</Meta>
              <Meta label="Baseline status">{r.data.baseline_status ?? 'not recorded in the current status sheet'}</Meta>
              <Meta label="Rule activation">{r.data.activation_status === 'not_authorised' ? 'Not authorised (no rule is active)' : r.data.activation_status}</Meta>
              <Meta label="Official URL">{r.data.official_url}</Meta>
              <Meta label="Publication">{r.data.publication_info}</Meta>
              <Meta label="Effective">{r.data.effective_info}</Meta>
              <Meta label="Version history">{r.data.version_history}</Meta>
              <Meta label="Superseded provisions">{r.data.superseded_provisions}</Meta>
              <Meta label="Outstanding questions">{r.data.outstanding_questions}</Meta>
            </dl>
            <p className="mt-3 text-xs text-slate-500">{r.data.notice}</p>
          </Card>
          <Card title="Documents and versions">
            {r.data.documents.length === 0 ? (
              <Alert tone="warn" testId="missing-document">
                No document has been acquired for this source. Its text is not available for retrieval.
              </Alert>
            ) : (
              <div className="space-y-4">
                {r.data.documents.map((d) => (
                  <div key={d.id} className="space-y-2">
                    <p className="text-sm font-medium">
                      {d.title} <Badge tone={d.acquisition_status === 'acquired' ? 'ok' : 'warn'}>{d.acquisition_status}</Badge>
                    </p>
                    {d.acquisition_note && <p className="text-xs text-slate-600">{d.acquisition_note}</p>}
                    {d.coverage_warnings.map((w) => (
                      <Alert key={w} tone="warn" testId="missing-document">
                        {w}
                      </Alert>
                    ))}
                    {d.versions.map((v) => (
                      <VersionBlock key={v.id} v={v} />
                    ))}
                  </div>
                ))}
              </div>
            )}
          </Card>
          <Card title="Status history">
            <Table headers={['Recorded', 'Origin', 'Status', 'Access / extraction result']} empty={r.data.status_history.length === 0}>
              {r.data.status_history.map((e, i) => (
                <tr key={i}>
                  <Td>{fmtDate(e.recorded_at)}</Td>
                  <Td>
                    {e.origin}
                    {e.batch ? ` · ${e.batch}` : ''}
                  </Td>
                  <Td>{e.status ?? '—'}</Td>
                  <Td>{[e.access_result, e.audit_status].filter(Boolean).join(' — ') || '—'}</Td>
                </tr>
              ))}
            </Table>
          </Card>
        </div>
      )}
    </>
  )
}

export function KnowledgeVersion({ id, current }: { id: string; current: string }) {
  const [offset, setOffset] = useState(0)
  const [clause, setClause] = useState('')
  const [applied, setApplied] = useState('')
  const v = useResource(() => get<KbVersion>(`/kb/versions/${id}`), [id])
  const ps = useResource(() => {
    const params = new URLSearchParams({ offset: String(offset), limit: '25' })
    if (applied) params.set('clause_ref', applied)
    return get<{ total: number; items: KbPassage[]; coverage_warnings: string[] }>(`/kb/versions/${id}/passages?${params}`)
  }, [id, offset, applied])
  return (
    <>
      <PageHeader title="Document version" subtitle="Passages in reading order, each with its exact location and checksum." />
      <KbTabs current={current} />
      {v.error ? <ErrorState error={v.error} /> : v.data && <VersionBlock v={v.data} />}
      <form
        className="my-4 flex items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          setOffset(0)
          setApplied(clause.trim())
        }}
      >
        <Field label="Clause / Box / Table label" name="clause" value={clause} onChange={setClause} required={false} />
        <Button type="submit" variant="secondary">
          Filter
        </Button>
      </form>
      {ps.error ? (
        <ErrorState error={ps.error} />
      ) : !ps.data ? (
        <Loading />
      ) : (
        <div className="space-y-3">
          <p className="text-xs text-slate-500">
            {ps.data.total} passages · showing {ps.data.total ? offset + 1 : 0}–{Math.min(offset + 25, ps.data.total)}
          </p>
          {ps.data.items.map((p) => (
            <PassageCard key={p.passage_id} p={p} />
          ))}
          <div className="flex gap-2">
            <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 25))}>
              Previous
            </Button>
            <Button variant="secondary" disabled={offset + 25 >= ps.data.total} onClick={() => setOffset(offset + 25)}>
              Next
            </Button>
          </div>
        </div>
      )}
    </>
  )
}

// --- requirement baseline ---------------------------------------------------------------------------
export function KnowledgeRequirements({ current }: { current: string }) {
  const [q, setQ] = useState('')
  const [applied, setApplied] = useState('')
  const [kind, setKind] = useState('')
  const [link, setLink] = useState('')
  const [offset, setOffset] = useState(0)
  const r = useResource(() => {
    const params = new URLSearchParams({ offset: String(offset), limit: '50' })
    if (applied) params.set('q', applied)
    if (kind) params.set('record_kind', kind)
    if (link) params.set('link_status', link)
    return get<{ total: number; items: KbRequirement[]; notice: string; facets: Record<string, Record<string, number>> }>(`/kb/requirements?${params}`)
  }, [applied, kind, link, offset])
  return (
    <>
      <PageHeader title="Requirement baseline" subtitle="Imported SA-4b requirement records (RTM). Statements are baseline paraphrases, not source text; none is an active rule." />
      <KbTabs current={current} />
      <Card>
        <form
          className="mb-4 grid gap-3 md:grid-cols-4"
          onSubmit={(e) => {
            e.preventDefault()
            setOffset(0)
            setApplied(q.trim())
          }}
        >
          <div className="md:col-span-2">
            <Field label="Requirement ID prefix or words" name="req-q" value={q} onChange={setQ} required={false} />
          </div>
          <Select
            label="Record kind"
            name="req-kind"
            value={kind}
            onChange={(v) => {
              setOffset(0)
              setKind(v)
            }}
            required={false}
            options={[
              ['requirement', 'Requirement'],
              ['parent', 'Parent'],
              ['atomic_child', 'Atomic child'],
              ['superseded', 'Superseded'],
            ]}
          />
          <Select
            label="Source location"
            name="req-link"
            value={link}
            onChange={(v) => {
              setOffset(0)
              setLink(v)
            }}
            required={false}
            options={Object.entries(LINK_STATUS_LABELS)}
          />
        </form>
        {r.error ? (
          <ErrorState error={r.error} />
        ) : !r.data ? (
          <Loading />
        ) : (
          <>
            <Alert tone="info" testId="requirements-notice">
              {r.data.notice}
            </Alert>
            <p className="my-2 text-xs text-slate-500">{r.data.total} records</p>
            <Table headers={['ID', 'Kind', 'Obligation', 'Baseline paraphrase', 'Source location']} empty={r.data.items.length === 0}>
              {r.data.items.map((x) => (
                <tr key={x.id} data-testid="requirement-row">
                  <Td>
                    <a className="font-mono text-brand-700 hover:underline" href={`#/app/kb/requirements/${x.req_id}`}>
                      {x.req_id}
                    </a>
                  </Td>
                  <Td>{x.record_kind === 'superseded' ? <Badge tone="warn">superseded</Badge> : x.record_kind}</Td>
                  <Td>{x.obligation_type}</Td>
                  <Td>
                    <span className="line-clamp-3">{x.statement}</span>
                  </Td>
                  <Td>{LINK_STATUS_LABELS[x.link_status ?? ''] ?? '—'}</Td>
                </tr>
              ))}
            </Table>
            <div className="mt-3 flex gap-2">
              <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>
                Previous
              </Button>
              <Button variant="secondary" disabled={offset + 50 >= r.data.total} onClick={() => setOffset(offset + 50)}>
                Next
              </Button>
            </div>
          </>
        )}
      </Card>
    </>
  )
}

export function KnowledgeRequirement({ reqId, current }: { reqId: string; current: string }) {
  const r = useResource(() => get<KbRequirementDetail>(`/kb/requirements/${encodeURIComponent(reqId)}`), [reqId])
  return (
    <>
      <PageHeader title={`Requirement ${reqId}`} subtitle="Provisional baseline record and, where found, the source passage at its stated location." />
      <KbTabs current={current} />
      {r.error ? (
        <ErrorState error={r.error} />
      ) : !r.data ? (
        <Loading />
      ) : (
        <div className="space-y-4">
          <Card title="Baseline record">
            <figure className="rounded-md border-l-4 border-indigo-300 bg-indigo-50 px-4 py-3" data-testid="baseline-paraphrase">
              <figcaption className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-indigo-700">
                Imported requirement statement — baseline paraphrase, not source text
              </figcaption>
              <p className="text-sm text-slate-900">{r.data.statement}</p>
            </figure>
            <dl className="mt-3">
              <Meta label="Status (verbatim)">{r.data.status_text}</Meta>
              <Meta label="Record kind">{r.data.record_kind}</Meta>
              <Meta label="Obligation type">{r.data.obligation_type}</Meta>
              <Meta label="Parent">{r.data.parent_req_id}</Meta>
              <Meta label="Source document (as recorded)">{r.data.source_document_text}</Meta>
              <Meta label="Stated location">{[r.data.clause_ref, r.data.pdf_page && `PDF p. ${r.data.pdf_page}`, r.data.printed_page && `printed ${r.data.printed_page}`].filter(Boolean).join(' · ')}</Meta>
              <Meta label="Lifecycle states">
                {Object.entries(r.data.states)
                  .map(([k, v]) => `${k}: ${v ?? '—'}`)
                  .join(' · ')}
              </Meta>
              <Meta label="Children">{r.data.children.map((c) => c.req_id).join(', ')}</Meta>
            </dl>
            <p className="mt-3 text-xs text-slate-500">{r.data.notice}</p>
          </Card>
          <Card title="Source location">
            <p className="mb-3 text-sm">
              Link status: <Badge tone={r.data.link_status === 'clause_located' ? 'ok' : 'warn'}>{LINK_STATUS_LABELS[r.data.link_status ?? ''] ?? 'none'}</Badge>
              {r.data.link_status === 'clause_located' && (
                <span className="ml-2 text-xs text-slate-500">The stated clause was found at the stated page. Wording is not compared: the statement is a paraphrase.</span>
              )}
            </p>
            {r.data.located_passage ? <PassageCard p={r.data.located_passage} /> : <Alert tone="warn">No source passage is linked to this record.</Alert>}
          </Card>
        </div>
      )}
    </>
  )
}

// --- ingestion -----------------------------------------------------------------------------------------
export function KnowledgeJobs({ current }: { current: string }) {
  const { summary, can } = useSession()
  const r = useResource(() => get<{ items: KbJob[]; counts: Record<string, number>; note: string }>('/kb/jobs'), [])
  const insts = summary?.institutions.filter((i) => i.permissions.includes('kb.institution.manage')) ?? []
  const [inst, setInst] = useState('')
  const [title, setTitle] = useState('')
  const [label, setLabel] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const [error, setError] = useState<unknown>(null)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!file || !inst) return
    setMsg(null)
    setError(null)
    try {
      const params = new URLSearchParams({ title, filename: file.name, version_label: label })
      const res = await upload<{ duplicate: boolean; version_id: string }>(`/kb/institutions/${inst}/documents?${params}`, file)
      setMsg(res.duplicate ? 'Identical file already registered: no new version was created.' : 'Registered as a new immutable version; extraction is queued.')
      r.reload()
    } catch (err) {
      setError(err)
    }
  }
  return (
    <>
      <PageHeader title="Ingestion" subtitle="Ingestion and embedding jobs you may manage, and registration of institution documents (SOPs, policies)." />
      <KbTabs current={current} />
      <div className="space-y-4">
        {can('kb.institution.manage') && insts.length > 0 && (
          <Card title="Register an institution document">
            <form onSubmit={submit} className="grid gap-3 md:grid-cols-2" data-testid="kb-upload-form">
              <Select label="Institution" name="up-inst" value={inst} onChange={setInst} options={insts.map((i): [string, string] => [i.id, i.name ?? i.code ?? i.id])} />
              <Field label="Document title" name="up-title" value={title} onChange={setTitle} maxLength={200} />
              <Field label="Version label" name="up-label" value={label} onChange={setLabel} maxLength={80} />
              <div>
                <label htmlFor="up-file" className="block text-sm font-medium text-slate-700">
                  File (PDF or DOCX; macro-enabled and legacy formats are refused)
                </label>
                <input id="up-file" type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="mt-1 block text-sm" />
              </div>
              <div className="md:col-span-2">
                <Button type="submit">Register document</Button>
              </div>
            </form>
            {msg && <Alert tone="success">{msg}</Alert>}
            {error !== null && <ErrorState error={error} />}
            <p className="mt-2 text-xs text-slate-500">Use synthetic or non-confidential documents only in this development build.</p>
          </Card>
        )}
        <Card title="Jobs" actions={<Button variant="secondary" onClick={r.reload}>Refresh</Button>}>
          {r.error ? (
            <ErrorState error={r.error} />
          ) : !r.data ? (
            <Loading />
          ) : (
            <>
              <p className="mb-2 text-xs text-slate-500">
                {Object.entries(r.data.counts)
                  .map(([k, v]) => `${k}: ${v}`)
                  .join(' · ')}{' '}
                — {r.data.note}
              </p>
              <Table headers={['Document', 'Kind', 'Status', 'Attempts', 'Error', 'Created']} empty={r.data.items.length === 0}>
                {r.data.items.map((j) => (
                  <tr key={j.id} data-testid="job-row">
                    <Td>{j.document_key ?? j.version_id}</Td>
                    <Td>{j.kind}</Td>
                    <Td>
                      <Badge tone={j.status === 'succeeded' ? 'ok' : j.status === 'failed' ? 'error' : 'neutral'}>{j.status}</Badge>
                    </Td>
                    <Td>
                      {j.attempts}/{j.max_attempts}
                    </Td>
                    <Td>{j.error_code ?? '—'}</Td>
                    <Td>{fmtDate(j.created_at)}</Td>
                  </tr>
                ))}
              </Table>
            </>
          )}
        </Card>
      </div>
    </>
  )
}
