import { useEffect, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import AccountForm from './AccountForm.jsx'
import ResearchGuide from './ResearchGuide.jsx'
import './App.css'

const markdownComponents = {
  h1: ({ children }) => <h2>{children}</h2>,
  h2: ({ children }) => (
    <h2 className={children === 'Reviewed research gaps' ? 'reviewed-gaps-heading' : undefined}>{children}</h2>
  ),
  a: ({ href, children }) => {
    const sourcePage = /^https:\/\/.+#page=\d+$/.test(href ?? '')
    return (
      <a href={href} target={sourcePage ? '_blank' : undefined} rel={sourcePage ? 'noreferrer' : undefined}>
        {children}
      </a>
    )
  },
  table: ({ children }) => (
    <>
      <p className="markdown-table-hint">Scroll to see all columns.</p>
      <div className="markdown-table" tabIndex={0} role="region" aria-label="Report table">
        <table>{children}</table>
      </div>
    </>
  ),
}

function ResearchMarkdown({ children }) {
  return (
    <div className="report-body">
      <Markdown components={markdownComponents} remarkPlugins={[remarkGfm]} skipHtml>
        {children}
      </Markdown>
    </div>
  )
}

function EvidenceCitation({ insight }) {
  if (!insight.page_number) return <span>Abstract quote</span>

  const label = `PDF page ${insight.page_number}`
  return insight.source_page_url
    ? <a href={insight.source_page_url} target="_blank" rel="noreferrer">{label}</a>
    : <span>{label}</span>
}

function PaperInsights({ jobId, paperId }) {
  const [record, setRecord] = useState(undefined)
  const [pending, setPending] = useState(null)
  const [error, setError] = useState('')
  const path = `/research-jobs/${jobId}/papers/${paperId}/insights`

  async function requestInsights(action) {
    const isLoad = action === 'load'
    const isRetry = action === 'retry'
    setPending(action)
    setError('')

    try {
      const response = await fetch(isRetry ? `${path}:retry` : path, { method: isLoad ? 'GET' : 'POST' })
      if (!response.ok) {
        const result = await response.json().catch(() => null)
        const fallback = isLoad ? 'Could not load paper insights.' : 'Could not extract paper insights.'
        throw new Error(typeof result?.detail === 'string' ? result.detail : fallback)
      }
      setRecord(await response.json())
    } catch (failure) {
      setError(failure.message)
    } finally {
      setPending(null)
    }
  }

  const loading = record === undefined
  const buttonAction = loading ? 'load' : record || error ? 'retry' : 'generate'
  const buttonLabel = loading ? 'Reload insights' : buttonAction === 'retry' ? 'Retry insights' : 'Generate insights'

  return (
    <details className="paper-insights" onToggle={(event) => {
      if (event.currentTarget.open && loading && !pending && !error) requestInsights('load')
    }}>
      <summary>Paper insights</summary>
      <div className="paper-insights-content">
        {pending && <p role="status">{pending === 'load' ? 'Loading insights…' : 'Extracting insights…'}</p>}
        {error && <p role="alert" className="error">{error}</p>}
        {record && (record.insights.length ? (
          <ul className="gap-citations" aria-label="Verified paper insights">
            {record.insights.map((insight, index) => (
              <li key={index}>
                <strong className="insight-category">{insight.category.replaceAll('_', ' ')}</strong>
                <p>{insight.claim}</p>
                <blockquote>{insight.evidence_quote}</blockquote>
                <EvidenceCitation insight={insight} />
              </li>
            ))}
          </ul>
        ) : <p>No verified insights were found for this paper.</p>)}
        {(!loading || error) && (
          <button type="button" disabled={pending !== null} onClick={() => requestInsights(buttonAction)}>
            {buttonLabel}
          </button>
        )}
      </div>
    </details>
  )
}

const workflowStages = {
  refine_topic: 'Refining the topic',
  review_topic: 'Review the suggested topic',
  discovery: 'Finding papers',
  select_papers: 'Choose papers to analyze',
  insights: 'Extracting paper insights',
  summary: 'Preparing research summary',
  gaps: 'Analyzing research gaps',
  review_gaps: 'Review research gaps',
  report: 'Compiling report draft',
}

const workflowStatusLabels = {
  pending: 'Pending',
  omitted: 'Omitted',
  queued: 'Queued',
  running: 'In progress',
  paused: 'Awaiting review',
  completed: 'Completed',
  failed: 'Failed',
}

function RefinementFields({ refinement, onChange }) {
  return (
    <div className="refinement-fields">
      <div className="refinement-field refinement-field-wide">
        <label htmlFor="refined-question">Suggested question</label>
        <input id="refined-question" maxLength={500} value={refinement.research_question}
          onChange={(event) => onChange({ ...refinement, research_question: event.target.value })} />
      </div>
      <div className="refinement-field">
        <label htmlFor="refined-terms">Suggested search terms</label>
        <input id="refined-terms" maxLength={500} value={refinement.search_terms}
          onChange={(event) => onChange({ ...refinement, search_terms: event.target.value })} />
      </div>
      <div className="refinement-field">
        <label htmlFor="refined-phrase">Alternate search phrases</label>
        <select id="refined-phrase" value="" onChange={(event) => onChange({
          ...refinement, search_terms: event.target.value,
        })}>
          <option value="" disabled>Choose a suggestion</option>
          {refinement.search_phrases.map((phrase, index) => (
            <option key={index} value={phrase}>{phrase}</option>
          ))}
        </select>
      </div>
      <p className="refinement-field-wide">
        <strong>Suggested keywords</strong> {refinement.keywords.join(', ')}
      </p>
      <div className="refinement-field refinement-field-wide">
        <label htmlFor="refined-scope">Proposed scope</label>
        <textarea id="refined-scope" rows={3} maxLength={800} value={refinement.scope}
          onChange={(event) => onChange({ ...refinement, scope: event.target.value })} />
      </div>
    </div>
  )
}

function GuidedTopicReview({ suggestions, busy, onApprove }) {
  const [draft, setDraft] = useState(() => ({ ...suggestions, search_terms: suggestions.search_phrases[0] }))
  return (
    <div className="topic-refinement">
      <h3>Review suggested refinement</h3>
      <RefinementFields refinement={draft} onChange={setDraft} />
      <div className="paper-selection-actions">
        <button type="button" disabled={busy || draft.research_question.trim().length < 5}
          onClick={() => onApprove(draft)}>
          Approve topic and find papers
        </button>
      </div>
    </div>
  )
}

function WorkflowPanel({ workflow, papers, canStart, busy, error, onStart, onApprove, onContinuePartial }) {
  const active = ['running', 'queued'].includes(workflow?.status)
  const choosing = workflow?.stage === 'select_papers'
  const reviewing = workflow?.stage === 'review_topic'
  const resume = workflow && workflow.status !== 'completed' && !choosing
  const titles = new Map(papers.map((paper) => [paper.id, paper.title]))
  const label = choosing ? 'Analyze selected papers' : workflow?.status === 'paused' ? 'Continue to report' :
    active ? 'Resume if interrupted' : resume ? 'Resume workflow' : 'Run research workflow'

  return (
    <section className="workflow-panel" aria-label="Research workflow">
      <div className="workflow-panel-heading">
        <div>
          <h4>Research workflow</h4>
          {workflow ? (
            <p role="status">
              {workflow.status === 'completed' ? 'Report draft is ready.' : workflowStages[workflow.stage]}
              {' '}
              <span className="workflow-status" data-status={workflow.status}>
                {workflowStatusLabels[workflow.status]}
              </span>
            </p>
          ) : <p>Select papers to generate insights, a summary, and a report draft.</p>}
        </div>
        {!reviewing && (
          <button type="button" disabled={busy || (!resume && !canStart)} onClick={() => onStart(Boolean(resume))}>
            {label}
          </button>
        )}
      </div>
      {workflow && (
        <>
          {workflow.stage === 'review_gaps' && workflow.status === 'paused' && (
            <p>Approve or reject each proposed gap below, then continue.</p>
          )}
          {reviewing && workflow.topic_suggestions && (
            <GuidedTopicReview suggestions={workflow.topic_suggestions} busy={busy} onApprove={onApprove} />
          )}
          {choosing && <p>Select the papers you want to include, then start the analysis.</p>}
          {workflow.can_continue_partial && (
            <div className="workflow-note">
              <p>You can retry unfinished papers or continue with papers that have verified insights.</p>
              <button type="button" disabled={busy} onClick={onContinuePartial}>
                Continue with verified evidence
              </button>
            </div>
          )}
          {workflow.paper_tasks.some((task) => task.status === 'omitted') && (
            <p className="workflow-note" role="status">This workflow uses partial evidence. See Paper progress for omitted papers.</p>
          )}
          {workflow.paper_tasks.length > 0 && <details>
            <summary>Paper progress</summary>
            <ul className="workflow-paper-list">
              {workflow.paper_tasks.map((task) => (
                <li key={task.paper_id}>
                  <strong>{titles.get(task.paper_id) || task.paper_id}</strong>
                  <span className="workflow-paper-state">
                    <span className="workflow-status" data-status={task.status}>{workflowStatusLabels[task.status]}</span>
                    {task.insight_count != null && (
                      <span>{task.insight_count} verified {task.insight_count === 1 ? 'insight' : 'insights'}</span>
                    )}
                  </span>
                  {task.error && <p className="workflow-paper-error">{task.error}</p>}
                </li>
              ))}
            </ul>
          </details>}
        </>
      )}
      {(error || workflow?.error) && <p role="alert" className="error">{error || workflow.error}</p>}
    </section>
  )
}

function JobSettings({ job, onUpdate, onDelete }) {
  const [topic, setTopic] = useState(job.topic)
  const [scope, setScope] = useState(job.research_scope ?? '')
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const changed = topic.trim() !== job.topic || scope.trim() !== (job.research_scope ?? '')

  async function changeJob(method) {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const response = await fetch(`/research-jobs/${job.id}`, {
        method,
        ...(method === 'PUT' ? {
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ topic: topic.trim(), research_scope: scope.trim() || null }),
        } : {}),
      })
      if (!response.ok) {
        const result = await response.json().catch(() => null)
        throw new Error(typeof result?.detail === 'string' ? result.detail : 'Could not update this job.')
      }
      if (method === 'DELETE') {
        onDelete()
      } else {
        const updated = await response.json()
        setTopic(updated.topic)
        setScope(updated.research_scope ?? '')
        onUpdate(updated)
        setMessage('Research job updated.')
      }
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <details className="job-settings">
      <summary>Manage research job</summary>
      <form onSubmit={(event) => { event.preventDefault(); changeJob('PUT') }}>
        <label htmlFor="edit-job-question">Research question</label>
        <input id="edit-job-question" value={topic} minLength={5} maxLength={500} required
          onChange={(event) => setTopic(event.target.value)} />
        <label htmlFor="edit-job-scope">Research scope (optional)</label>
        <textarea id="edit-job-scope" value={scope} maxLength={800} rows={2}
          onChange={(event) => setScope(event.target.value)} />
        <p className="search-terms-help">For a different question after analysis, create a new job so each report stays tied to its evidence.</p>
        <div className="paper-selection-actions">
          <button type="submit" disabled={busy || !changed || topic.trim().length < 5}>Save job details</button>
          {!confirmDelete && <button type="button" className="secondary-action" disabled={busy}
            onClick={() => setConfirmDelete(true)}>Delete research job</button>}
        </div>
      </form>
      {confirmDelete && (
        <div className="job-delete-confirm">
          <p>Delete this job and its saved results permanently?</p>
          <div className="paper-selection-actions">
            <button type="button" className="delete-job-button" disabled={busy}
              onClick={() => changeJob('DELETE')}>Delete permanently</button>
            <button type="button" className="secondary-action" disabled={busy}
              onClick={() => setConfirmDelete(false)}>Cancel</button>
          </div>
        </div>
      )}
      {message && <p role="status">{message}</p>}
      {error && <p role="alert" className="error">{error}</p>}
    </details>
  )
}

const reportSections = [
  ['literature_review', 'Literature review', 'Findings, limitations, and open questions from your sources.'],
  ['methods_comparison', 'Methods comparison', 'A side-by-side view of reported methods and supporting quotes.'],
  ['research_gaps', 'Reviewed research gaps', 'The gaps you approved and the evidence behind them.'],
]

function ReportPreferences({ job, onSave }) {
  const saved = job.hidden_report_sections ?? []
  const [hidden, setHidden] = useState(saved)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const changed = reportSections.some(([id]) => saved.includes(id) !== hidden.includes(id))

  async function save(event) {
    event.preventDefault()
    setBusy(true)
    setMessage('')
    setError('')
    try {
      const response = await fetch(`/research-jobs/${job.id}/report-preferences`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ hidden_report_sections: hidden }),
      })
      const result = await response.json().catch(() => null)
      if (!response.ok || !Array.isArray(result?.hidden_report_sections)) {
        throw new Error('Could not save report preferences. Try again.')
      }
      onSave(result.hidden_report_sections)
      setHidden(result.hidden_report_sections)
      setMessage('Preferences saved for the next report draft.')
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <details className="job-settings report-preferences">
      <summary>
        <span>Report preferences</span>
        <span className="report-section-count">{reportSections.length - saved.length} of {reportSections.length} optional sections</span>
      </summary>
      <form onSubmit={save}>
        <fieldset disabled={busy}>
          <legend>Include in your next draft</legend>
          <div className="report-section-options">
            {reportSections.map(([id, label, description]) => (
              <label className="report-section-option" key={id}>
                <input type="checkbox" checked={!hidden.includes(id)} aria-labelledby={`report-section-${id}`}
                  aria-describedby={`report-section-${id}-description`} onChange={(event) => {
                    setHidden(event.target.checked ? hidden.filter((section) => section !== id) : [...hidden, id])
                    setMessage('')
                    setError('')
                  }} />
                <span>
                  <strong id={`report-section-${id}`}>{label}</strong>
                  <span id={`report-section-${id}-description`}>{description}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>
        <p className="report-preferences-help">The summary and references are always included. Generate a new draft to apply your choices to the report and PDF.</p>
        <div className="report-preferences-actions">
          <button className="primary-action" type="submit" disabled={busy || !changed}>
            {busy ? 'Saving…' : 'Save report preferences'}
          </button>
          {message && <p role="status">{message}</p>}
        </div>
        {error && <p role="alert" className="error">{error}</p>}
      </form>
    </details>
  )
}

function ReportReview({ jobId }) {
  const [review, setReview] = useState(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    fetchJobData(jobId, 'reports/review', 'Could not load report review.', controller.signal)
      .then(setReview)
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure.message)
      })
    return () => controller.abort()
  }, [jobId])

  async function decide(decision) {
    setBusy(true)
    setError('')
    try {
      const response = await fetch(`/research-jobs/${jobId}/reports/review`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ revision: review.revision, decision, note: note.trim() || null }),
      })
      const result = await response.json()
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Could not save review.')
      setReview(result)
      setNote('')
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  if (!review && !error) return null

  const labels = { pending_review: 'Pending review', approved: 'Approved', revision_requested: 'Revisions requested' }
  return (
    <section className="report-review" aria-label="Report review">
      {error && <p role="alert" className="error">{error}</p>}
      {review && (
        <>
          <div className="report-review-heading">
            <h4>Report review</h4>
            <p role="status" className="workflow-status" data-status={review.status}>{labels[review.status]}</p>
          </div>
          {review.note && <p>Reviewer feedback: {review.note}</p>}
          {review.status === 'pending_review' && (
            <>
              <p className="review-explainer">
                Approve to mark this draft reviewed. Request revisions to save feedback for the next draft.
              </p>
              <label htmlFor="report-review-note">Revision notes</label>
              <textarea id="report-review-note" value={note} maxLength={2000} rows={2}
                onChange={(event) => setNote(event.target.value)} />
              <div className="paper-selection-actions">
                <button type="button" disabled={busy} onClick={() => decide('approved')}>Approve report</button>
                <button className="secondary-action" type="button" disabled={busy || !note.trim()} onClick={() => decide('revision_requested')}>
                  Request revisions
                </button>
              </div>
            </>
          )}
          {review.status === 'revision_requested' && (
            <p>Your feedback is saved. Return to the research job, update the source selection, insights, or gap decisions as needed, then generate a new draft. PaperX keeps your note for the next review.</p>
          )}
        </>
      )}
    </section>
  )
}

async function fetchJobData(jobId, resource, errorMessage, signal) {
  const response = await fetch(`/research-jobs/${jobId}/${resource}`, { signal })
  if (!response.ok) throw new Error(errorMessage)
  return response.json()
}

const itemsPerPage = 8

async function fetchAllPages(path, errorMessage, signal) {
  const items = []
  const limit = 100

  for (let skip = 0; ; skip += limit) {
    const response = await fetch(`${path}?skip=${skip}&limit=${limit}`, { signal })
    if (!response.ok) throw new Error(errorMessage)
    const page = await response.json()
    items.push(...page)
    if (page.length < limit) return items
  }
}

function ListPagination({ page, count, onChange, label }) {
  const last = Math.ceil(count / itemsPerPage)
  if (last <= 1) return null

  return (
    <nav className="list-pagination" aria-label={label}>
      <button type="button" disabled={page <= 1} onClick={() => onChange(page - 1)}>Previous</button>
      <span aria-live="polite">Page {page} of {last}</span>
      <button type="button" disabled={page >= last} onClick={() => onChange(page + 1)}>Next</button>
    </nav>
  )
}

function pageItems(items, page) {
  const start = (page - 1) * itemsPerPage
  return items.slice(start, start + itemsPerPage)
}

const pdfStatusLabels = {
  no_pdf: 'No PDF link',
  not_checked: 'PDF not yet checked',
  ready: 'Full text ready',
  unavailable: 'PDF text unavailable',
}

const pdfActionLabels = {
  not_checked: 'Check PDF',
  ready: 'Refresh PDF',
  unavailable: 'Retry PDF',
}

const jobStatusLabels = {
  PENDING: 'Pending',
  RUNNING: 'In progress',
  PARTIALLY_COMPLETED: 'Partially completed',
  COMPLETED: 'Completed',
  FAILED: 'Failed',
}

function App() {
  const [account, setAccount] = useState(null)
  const [sessionLoading, setSessionLoading] = useState(true)
  const [sessionError, setSessionError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    fetch('/auth/session', { signal: controller.signal })
      .then(async (response) => {
        if (response.status === 401) return null
        if (!response.ok) throw new Error('Could not check your session.')
        return response.json()
      })
      .then(setAccount)
      .catch((failure) => {
        if (failure.name !== 'AbortError') setSessionError(failure.message)
      })
      .finally(() => {
        if (!controller.signal.aborted) setSessionLoading(false)
      })
    return () => controller.abort()
  }, [])

  async function signOut() {
    setSessionError('')
    try {
      const response = await fetch('/auth/session', { method: 'DELETE' })
      if (!response.ok) throw new Error('Could not sign out. Please try again.')
      setAccount(null)
      window.location.hash = '#/workspace'
    } catch (failure) {
      setSessionError(failure.message)
    }
  }

  return (
    <>
      <WorkspaceApp key={account?.id ?? 'guest'} account={account}
        sessionLoading={sessionLoading} sessionError={sessionError}
        onSignIn={(nextAccount) => {
          setSessionError('')
          setAccount(nextAccount)
        }}
        onSignOut={signOut} />
      <footer className="home-footer">
        <div className="home-section-inner footer-inner">
          <div className="footer-about">
            <a className="brand" href="#home"><span className="brand-mark" aria-hidden="true">X</span>PaperX</a>
            <p>Find academic papers, check the quotes behind saved insights, and compare sources in a cited research report.</p>
          </div>
          <nav className="footer-links" aria-labelledby="footer-explore">
            <h2 id="footer-explore">Explore PaperX</h2>
            <a href="#home">Home</a>
            <a href="#/guide">How it works</a>
            <a href="#/workspace">Research workspace</a>
          </nav>
          <div className="footer-tip">
            <h2>Save a report as PDF</h2>
            <p>Open a saved report, choose <strong>Save report as PDF</strong>, and select <strong>Save as PDF</strong> in the browser print dialog.</p>
          </div>
        </div>
      </footer>
    </>
  )
}

function WorkspaceApp({ account, sessionLoading, sessionError, onSignIn, onSignOut }) {
  const [jobs, setJobs] = useState([])
  const [jobFilter, setJobFilter] = useState('')
  const [jobStatusFilter, setJobStatusFilter] = useState('')
  const availableStatuses = new Set(jobs.map((job) => job.status))
  const statusFilters = Object.entries({ '': 'All jobs', ...jobStatusLabels }).filter(([status]) =>
    (status !== 'PARTIALLY_COMPLETED' && status !== 'FAILED') || availableStatuses.has(status),
  )
  const activeStatusFilter = statusFilters.some(([status]) => status === jobStatusFilter) ? jobStatusFilter : ''
  const [jobPage, setJobPage] = useState(1)
  const [paperPage, setPaperPage] = useState(1)
  const visibleJobs = jobs.filter((job) =>
    (!activeStatusFilter || job.status === activeStatusFilter) &&
    job.topic.toLowerCase().includes(jobFilter.trim().toLowerCase()),
  )
  const currentJobPage = Math.min(jobPage, Math.max(1, Math.ceil(visibleJobs.length / itemsPerPage)))
  const [topic, setTopic] = useState('')
  const [newSearchTerms, setNewSearchTerms] = useState('')
  const [researchScope, setResearchScope] = useState('')
  const [refinement, setRefinement] = useState(null)
  const [refining, setRefining] = useState(false)
  const [refinementError, setRefinementError] = useState('')
  const [workflowSnapshot, setWorkflowSnapshot] = useState(null)
  const [workflowRefresh, setWorkflowRefresh] = useState(0)
  const [workflowError, setWorkflowError] = useState('')
  const [workflowLoadError, setWorkflowLoadError] = useState(null)
  const [workflowSubmitting, setWorkflowSubmitting] = useState(false)
  const [searchTermsDraft, setSearchTermsDraft] = useState(null)
  const [savingSearchTermsJob, setSavingSearchTermsJob] = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [papersByJob, setPapersByJob] = useState({})
  const [selectedPapersByJob, setSelectedPapersByJob] = useState({})
  const [summarizingJob, setSummarizingJob] = useState(null)
  const [summaryByJob, setSummaryByJob] = useState({})
  const [searchingJob, setSearchingJob] = useState(null)
  const [emptySearchByJob, setEmptySearchByJob] = useState({})
  const [broadenedSearchJob, setBroadenedSearchJob] = useState(null)
  const [analyzingJob, setAnalyzingJob] = useState(null)
  const [checkingPdf, setCheckingPdf] = useState(null)
  const [analysisByJob, setAnalysisByJob] = useState({})
  const [reportByJob, setReportByJob] = useState({})
  const [generatingReportJob, setGeneratingReportJob] = useState(null)
  const [route, setRoute] = useState(() => window.location.hash)
  const [savedJobLoad, setSavedJobLoad] = useState(null)
  const [savedJobRetry, setSavedJobRetry] = useState(0)
  const jobRoute = /^#\/workspace\/jobs\/([^/]+)(\/report)?\/?$/.exec(route)
  const activeJobId = jobRoute?.[1]
  const viewingReport = Boolean(jobRoute?.[2])
  const activeJob = jobs.find((job) => String(job.id) === activeJobId)
  const savedJobId = activeJob?.id
  const loadingSavedJob = savedJobLoad?.jobId !== savedJobId
  const savedJobError = savedJobLoad?.jobId === savedJobId ? savedJobLoad?.error : null

  useEffect(() => {
    if (!savedJobId) return

    const controller = new AbortController()
    const { signal } = controller

    Promise.all([
      fetchAllPages('/research-jobs/' + savedJobId + '/papers', 'Could not load saved papers.', signal),
      fetchJobData(savedJobId, 'summaries', 'Could not load saved summaries.', signal),
      fetchJobData(savedJobId, 'gap-analyses', 'Could not load saved gap analyses.', signal),
      fetchJobData(savedJobId, 'reports/latest', 'Could not load the saved report.', signal),
    ]).then(([papers, summaries, analyses, savedReport]) => {
      if (signal.aborted) return
      setPapersByJob((previous) => ({ ...previous, [savedJobId]: papers }))
      setSummaryByJob((previous) => ({ ...previous, [savedJobId]: summaries[0] ?? null }))
      setAnalysisByJob((previous) => ({ ...previous, [savedJobId]: analyses[0] ?? null }))
      setReportByJob((previous) => ({ ...previous, [savedJobId]: savedReport.report }))
      setSavedJobLoad({ jobId: savedJobId })
    }).catch((error) => {
      if (!signal.aborted) {
        setSavedJobLoad({ jobId: savedJobId, error: error.message })
      }
    })

    return () => controller.abort()
  }, [savedJobId, savedJobRetry])

  useEffect(() => {
    if (!savedJobId) return
    const controller = new AbortController()
    const { signal } = controller
    let timer
    let lastStatus

    async function pollWorkflow() {
      try {
        const workflow = await fetchJobData(savedJobId, 'workflow', 'Could not load workflow status.', signal)
        if (signal.aborted) return
        setWorkflowSnapshot({ jobId: savedJobId, workflow })
        const status = workflow?.status
        if (status === 'queued' || status === 'running') {
          timer = setTimeout(pollWorkflow, 1500)
        } else if (workflow?.stage === 'select_papers') {
          const [papers, job] = await Promise.all([
            fetchAllPages(`/research-jobs/${savedJobId}/papers`, 'Could not load discovered papers.', signal),
            fetch(`/research-jobs/${savedJobId}`, { signal }).then((response) => response.ok ? response.json() : null),
          ])
          if (signal.aborted) return
          setPapersByJob((previous) => ({ ...previous, [savedJobId]: papers }))
          if (job) setJobStatus(savedJobId, job.status)
        } else if (status && status !== lastStatus && ['paused', 'completed'].includes(status)) {
          const [summaries, analyses, report] = await Promise.all([
            fetchJobData(savedJobId, 'summaries', 'Could not load summaries.', signal),
            fetchJobData(savedJobId, 'gap-analyses', 'Could not load gap analyses.', signal),
            fetchJobData(savedJobId, 'reports/latest', 'Could not load the report.', signal),
          ])
          if (signal.aborted) return
          setSummaryByJob((previous) => ({ ...previous, [savedJobId]: summaries[0] ?? null }))
          setAnalysisByJob((previous) => ({ ...previous, [savedJobId]: analyses[0] ?? null }))
          setReportByJob((previous) => ({ ...previous, [savedJobId]: report.report }))
          if (status === 'completed') setJobStatus(savedJobId, 'COMPLETED')
        }
        lastStatus = status
      } catch (failure) {
        if (!signal.aborted) {
          setWorkflowLoadError({ jobId: savedJobId, message: failure.message })
          timer = setTimeout(pollWorkflow, 3000)
        }
        return
      }
      setWorkflowLoadError(null)
    }

    pollWorkflow()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [savedJobId, workflowRefresh])

  useEffect(() => {
    function handleRouteChange() {
      const hash = window.location.hash
      setRoute(hash)
      setPaperPage(1)
      setWorkflowError('')
      if (!hash || hash === '#' || hash === '#home' || hash === '#/guide' || hash.startsWith('#/workspace')) window.scrollTo(0, 0)
    }

    window.addEventListener('hashchange', handleRouteChange)
    return () => window.removeEventListener('hashchange', handleRouteChange)
  }, [])


  async function loadJobs() {
    try {
      setJobs(await fetchAllPages('/research-jobs', 'Could not load research jobs.'))
      setError('')
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

useEffect(() => {
  if (!account) return
  const controller = new AbortController()

  fetchAllPages('/research-jobs', 'Could not load research jobs.', controller.signal)
    .then((data) => {
      setJobs(data)
      setError('')
    })
    .catch((err) => {
      if (err.name !== 'AbortError') setError(err.message)
    })
    .finally(() => {
      if (!controller.signal.aborted) setLoading(false)
    })

  return () => controller.abort()
}, [account])
  async function refineTopic() {
    setRefining(true)
    setRefinementError('')
    try {
      const response = await fetch('/research-jobs/refine-topic', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ topic: topic.trim() }),
      })
      const result = await response.json()
      if (!response.ok) {
        throw new Error(typeof result.detail === 'string' ? result.detail : 'Could not refine the topic.')
      }
      setRefinement({ ...result, search_terms: result.search_phrases[0] })
    } catch (failure) {
      setRefinementError(failure.message)
    } finally {
      setRefining(false)
    }
  }

  function acceptRefinement() {
    setTopic(refinement.research_question.trim())
    setNewSearchTerms(refinement.search_terms.trim())
    setResearchScope(refinement.scope.trim())
    setRefinement(null)
  }

  async function submitWorkflow(jobId, action = '') {
    setWorkflowSubmitting(true)
    setWorkflowError('')
    try {
      const response = await fetch(`/research-jobs/${jobId}/workflow${action}`, {
        method: 'POST',
        ...(action ? {} : {
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ paper_ids: selectedPapersByJob[jobId] || [] }),
        }),
      })
      const workflow = await response.json()
      if (!response.ok) {
        throw new Error(typeof workflow.detail === 'string' ? workflow.detail : 'Could not start the workflow.')
      }
      setWorkflowSnapshot({ jobId, workflow })
      setWorkflowRefresh((previous) => previous + 1)
    } catch (failure) {
      setWorkflowError(failure.message)
    } finally {
      setWorkflowSubmitting(false)
    }
  }

  async function startGuidedWorkflow() {
    setSaving(true)
    setError('')
    try {
      const response = await fetch('/research-jobs/workflow:start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ topic: topic.trim() }),
      })
      const job = await response.json()
      if (!response.ok) throw new Error(typeof job.detail === 'string' ? job.detail : 'Could not start the guided workflow.')
      setJobs((previous) => [job, ...previous])
      setTopic('')
      setNewSearchTerms('')
      setResearchScope('')
      setRefinement(null)
      setRefinementError('')
      setJobPage(1)
      window.location.hash = `#/workspace/jobs/${job.id}`
    } catch (failure) {
      setError(failure.message)
    } finally {
      setSaving(false)
    }
  }

  async function approveGuidedTopic(jobId, draft) {
    setWorkflowSubmitting(true)
    setWorkflowError('')
    try {
      const response = await fetch(`/research-jobs/${jobId}/workflow:approve-topic`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          topic: draft.research_question.trim(),
          search_terms: draft.search_terms.trim() || null,
          research_scope: draft.scope.trim() || null,
        }),
      })
      const job = await response.json()
      if (!response.ok) throw new Error(typeof job.detail === 'string' ? job.detail : 'Could not approve the topic.')
      setJobs((previous) => previous.map((item) => item.id === jobId ? job : item))
      setWorkflowRefresh((previous) => previous + 1)
    } catch (failure) {
      setWorkflowError(failure.message)
    } finally {
      setWorkflowSubmitting(false)
    }
  }

  async function createJob(event) {
    event.preventDefault()
    const trimmedTopic = topic.trim()
    if (!trimmedTopic) return

    setSaving(true)
    setError('')

    try {
      const response = await fetch('/research-jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          topic: trimmedTopic,
          search_terms: newSearchTerms.trim() || null,
          research_scope: researchScope || null,
        }),
      })

      if (!response.ok) throw new Error('Could not create the research job.')

      setTopic('')
      setNewSearchTerms('')
      setResearchScope('')
      setRefinement(null)
      setRefinementError('')
      setJobPage(1)
      await loadJobs()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }
  async function loadLatestSummary(jobId) {
    const summaries = await fetchJobData(jobId, 'summaries', 'Could not load saved summaries.')
    setSummaryByJob((previous) => ({ ...previous, [jobId]: summaries[0] ?? null }))
  }

  async function loadLatestAnalysis(jobId) {
    const analyses = await fetchJobData(jobId, 'gap-analyses', 'Could not load saved gap analyses.')
    setAnalysisByJob((previous) => ({ ...previous, [jobId]: analyses[0] ?? null }))
  }

  function jobStatusLabel(job) {
    const status = searchingJob === job.id && job.status === 'PENDING' ? 'RUNNING' : job.status
    return jobStatusLabels[status] ?? status
  }

  function setJobStatus(jobId, status) {
    setJobs((previous) => previous.map((job) =>
      job.id === jobId ? { ...job, status } : job
    ))
  }

  async function generateReport(jobId) {
    const summary = summaryByJob[jobId]
    const analysis = analysisByJob[jobId]
    if (!summary?.id) return

    setGeneratingReportJob(jobId)
    setError('')

    try {
      const response = await fetch(`/research-jobs/${jobId}/reports:generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          summary_id: summary.id,
          gap_analysis_id: analysis?.id ?? null,
        }),
      })

      const result = await response.json()
      if (!response.ok) {
        throw new Error(result.detail || 'Report generation failed.')
      }

      setReportByJob((previous) => ({
        ...previous,
        [jobId]: result.report,
      }))
      setJobStatus(jobId, 'COMPLETED')
      if (window.location.hash === `#/workspace/jobs/${jobId}`) {
        window.location.hash = `#/workspace/jobs/${jobId}/report`
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setGeneratingReportJob(null)
    }
  }
  async function reviewGap(jobId, index, reviewStatus) {
    const analysis = analysisByJob[jobId]
    if (!analysis) return

    setError('')

    try {
      const response = await fetch(
        `/research-jobs/${jobId}/gap-analyses/${analysis.id}/review`,
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            gap_index: index,
            review_status: reviewStatus,
          }),
        },
      )

      const updated = await response.json()
      if (!response.ok) {
        throw new Error(updated.detail || 'Could not review this gap.')
      }

      setAnalysisByJob((previous) => ({
        ...previous,
        [jobId]: updated,
      }))
    } catch (err) {
      setError(err.message)
    }
  }
  async function refreshJobPapers(jobId) {
    const papers = await fetchAllPages('/research-jobs/' + jobId + '/papers', 'Could not load the saved papers.')
    setPapersByJob((previous) => ({ ...previous, [jobId]: papers }))
  }

  async function checkPaperPdf(jobId, paperId) {
    setCheckingPdf(paperId)
    setError('')
    try {
      const response = await fetch(`/research-jobs/${jobId}/papers/${paperId}/pdf:retry`, { method: 'POST' })
      const paper = await response.json()
      if (!response.ok) throw new Error(paper.detail || 'Could not check PDF.')
      setPapersByJob((previous) => ({
        ...previous,
        [jobId]: (previous[jobId] ?? []).map((savedPaper) => savedPaper.id === paperId ? paper : savedPaper),
      }))
    } catch (err) {
      setError(err.message)
    } finally {
      setCheckingPdf(null)
    }
  }

  async function analyzeGaps(jobId) {
    const paperIds = selectedPapersByJob[jobId] || []
    if (paperIds.length === 0) return

    setAnalyzingJob(jobId)
    setError('')

    try {
      const response = await fetch(`/research-jobs/${jobId}/papers:analyze-gaps`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ paper_ids: paperIds }),
      })

      const result = await response.json()
      if (!response.ok) {
        throw new Error(result.detail || 'Gap analysis failed.')
      }

      await loadLatestAnalysis(jobId)
    } catch (err) {
      setError(err.message)
    } finally {
      await refreshJobPapers(jobId).catch((err) => setError((current) => current || err.message))
      setAnalyzingJob(null)
    }
  }
  async function generateSummary(jobId) {
    const paperIds = selectedPapersByJob[jobId] || []
    if (paperIds.length === 0) return

    setSummarizingJob(jobId)
    setError('')

    try {
      const response = await fetch(
        `/research-jobs/${jobId}/papers:generate-summary`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ paper_ids: paperIds }),
        },
      )

      const result = await response.json()
      if (!response.ok) {
        throw new Error(result.detail || 'Summary generation failed.')
      }

    await loadLatestSummary(jobId)
    } catch (err) {
      setError(err.message)
    } finally {
      setSummarizingJob(null)
    }
  }
  function togglePaper(jobId, paperId) {
    setSelectedPapersByJob((previous) => {
        const selected = previous[jobId] || []
          return {
            ...previous,
            [jobId]: selected.includes(paperId)
              ? selected.filter((id) => id !== paperId)
              : [...selected, paperId],
          }
      })
  }
  async function saveSearchTerms(job, searchTerms) {
    setSavingSearchTermsJob(job.id)
    setBroadenedSearchJob(null)
    setError('')
    setEmptySearchByJob((previous) => ({ ...previous, [job.id]: false }))

    try {
      const response = await fetch(`/research-jobs/${job.id}/paper-search-terms`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ search_terms: searchTerms || null }),
      })
      if (!response.ok) throw new Error('Could not save paper search terms. Please try again.')

      const updatedJob = await response.json()
      setJobs((previous) => previous.map((item) =>
        item.id === job.id ? { ...item, search_terms: updatedJob.search_terms } : item
      ))
      setSearchTermsDraft((draft) => draft?.jobId === job.id ? null : draft)
    } catch (err) {
      setError(err.message)
    } finally {
      setSavingSearchTermsJob(null)
    }
  }

  async function searchPapers(jobId) {
  setSearchingJob(jobId)
  setBroadenedSearchJob(null)
  setError('')
  setEmptySearchByJob((previous) => ({ ...previous, [jobId]: false }))

  try {
    const response = await fetch(`/research-jobs/${jobId}/papers:search`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ max_results: 5, broaden_if_empty: true }),
    })

    const jobResponse = await fetch('/research-jobs/' + jobId).catch(() => null)
    if (jobResponse?.ok) {
      const updatedJob = await jobResponse.json()
      setJobStatus(jobId, updatedJob.status)
    }

    if (!response.ok) {
      const result = await response.json().catch(() => ({}))
      throw new Error(result.detail || 'Paper search failed.')
    }

    const results = await response.json()
    await refreshJobPapers(jobId)
    setEmptySearchByJob((previous) => ({ ...previous, [jobId]: results.length === 0 }))
    if (results.length && response.headers.get('X-PaperX-Search-Retried') === 'true') setBroadenedSearchJob(jobId)
  } catch (err) {
    setError(err.message)
  } finally {
    setSearchingJob(null)
  }
}

if (route === '#/guide') return <ResearchGuide />

if (route !== '#/workspace' && route !== '#/workspace/' && !jobRoute) {
  return (
    <main className="home" id="home">
      <header className="home-nav">
        <span className="brand"><span className="brand-mark" aria-hidden="true">X</span>PaperX</span>
        <nav aria-label="Homepage">
          <a href="#/guide">How it works</a>
          <a href="#features">Features</a>
        </nav>
        <a className="home-action home-action-secondary" href="#/workspace">Open workspace</a>
      </header>

      <section className="home-hero">
        <div>
          <h1>From research question to cited report.</h1>
          <p>Discover papers, save insights with verified quotes, and compare methods across sources in a report you can export as PDF.</p>
          <div className="home-hero-actions">
            <a className="home-action" href="#/workspace">Start researching <span aria-hidden="true">↗</span></a>
            <a href="#/guide">See how it works</a>
          </div>
        </div>
        <img className="home-image" src={import.meta.env.BASE_URL + 'paperx-research-desk.webp'}
          alt="Research papers with charts and a silver pen on a light desk" width="1200" height="900" fetchPriority="high" />
      </section>

      <section className="home-steps" id="workflow">
        <div className="home-section-inner">
          <h2>How it works</h2>
          <ol className="step-grid">
            <li id="discover-papers">
              <h3>Ask a question</h3>
              <p>Choose a topic and use keywords to find papers.</p>
            </li>
            <li id="review-gaps">
              <h3>Review the evidence</h3>
              <p>Read the papers and check the quotes behind the findings.</p>
            </li>
            <li id="export-report">
              <h3>Save a cited report</h3>
              <p>Compare methods and export your report as a PDF.</p>
            </li>
          </ol>
          <div className="home-steps-link">
            <a className="home-action home-action-secondary" href="#/guide">Read the full guide</a>
          </div>
        </div>
      </section>

      <section className="home-features" id="features">
        <img className="home-image" src={import.meta.env.BASE_URL + 'paperx-research-notes.webp'}
          alt="Open research notebook beside a stack of academic papers" width="1200" height="900" loading="lazy" />
        <div>
          <h2>What you can do in PaperX</h2>
          <dl className="home-feature-list">
            <div>
              <dt>Organize research jobs</dt>
              <dd>Find saved jobs by topic or status and reopen their papers, summaries, and reports.</dd>
            </div>
            <div>
              <dt>Save and verify per-paper evidence</dt>
              <dd>Reopen saved insights with source quotes and PDF page links when available. Retry one paper from its own insights panel.</dd>
            </div>
            <div>
              <dt>Compare evidence across papers</dt>
              <dd>Group findings by theme and compare reported methods alongside verified quotes. The report shows which cited papers have saved evidence.</dd>
            </div>
            <div>
              <dt>Open and export saved reports</dt>
              <dd>Choose which optional sections to include, review the saved report, and export it as a PDF.</dd>
            </div>
          </dl>
          <details className="home-faq">
            <summary>What sources does PaperX use?</summary>
            <p>Summaries use the abstracts of selected papers. Paper insights use available PDF passages and can use abstracts when full text is unavailable. Citations identify which source the quote came from.</p>
          </details>
        </div>
      </section>
    </main>
  )
}
  if (!account) {
    return (
      <main className="app">
        <header className="header">
          <span className="brand"><span className="brand-mark" aria-hidden="true">X</span>PaperX</span>
          <nav className="workspace-help-nav" aria-label="Help and home">
            <a className="workspace-home-link" href="#">Home</a>
            <a className="workspace-home-link" href="#/guide">Guide</a>
          </nav>
        </header>
        {sessionError && <p role="alert">{sessionError}</p>}
        {sessionLoading ? <p role="status">Checking your session…</p> : <AccountForm onSignIn={onSignIn} />}
      </main>
    )
  }

  return (
    <main className="app">
      <header className="header">
        <span className="brand"><span className="brand-mark" aria-hidden="true">X</span>PaperX</span>
        <nav className="workspace-help-nav" aria-label="Help and home">
            <a className="workspace-home-link" href="#">Home</a>
            <a className="workspace-home-link" href="#/guide">Guide</a>
          </nav>
        <button className="workspace-sign-out" type="button" onClick={onSignOut}>Sign out</button>
      </header>
      {sessionError && <p role="alert">{sessionError}</p>}

      {!activeJobId && <><section className="intro">
        <h1>Research workspace</h1>
        <p>Create a research job to begin discovering papers and building your report.</p>
      </section>

      <section className="panel new-job-panel">
        <h2>New research job</h2>
        <form onSubmit={createJob} className="create-form">
          <div className="research-inputs">
            <div>
              <label htmlFor="topic">Research question</label>
              <input
                id="topic"
                value={topic}
                onChange={(event) => setTopic(event.target.value)}
                placeholder="How can satellite imagery improve solar forecasts?"
                minLength={5}
                maxLength={500}
                required
              />
            </div>
            <div>
              <label htmlFor="new-search-terms">Paper search terms (optional)</label>
              <input
                id="new-search-terms"
                value={newSearchTerms}
                onChange={(event) => setNewSearchTerms(event.target.value)}
                placeholder="satellite imagery solar irradiance forecasting"
                maxLength={500}
              />
            </div>
          </div>
          <div className="paper-selection-actions">
            <button className="secondary-action" disabled={saving} type="submit">Create job</button>
            <button className="secondary-action" type="button" disabled={saving || refining || topic.trim().length < 2} onClick={refineTopic}>
              {refining ? 'Refining…' : 'Refine topic'}
            </button>
            <button className="primary-action" type="button" disabled={saving || refining || topic.trim().length < 2}
              onClick={startGuidedWorkflow}>Start guided workflow</button>
          </div>
          {refinementError && <p role="alert" className="error">{refinementError}</p>}
          {refinement && (
            <div className="topic-refinement">
              <h3>Review suggested refinement</h3>
              <RefinementFields refinement={refinement} onChange={setRefinement} />
              <div className="paper-selection-actions">
                <button type="button" disabled={refinement.research_question.trim().length < 5}
                  onClick={acceptRefinement}>Use suggestions</button>
                <button className="secondary-action" type="button" onClick={() => setRefinement(null)}>Discard suggestions</button>
              </div>
            </div>
          )}
          {researchScope && <p className="search-terms-help">Research scope: {researchScope}</p>}
        </form>
      </section></>}

      <section className="jobs-section">
        {activeJobId ? (
          <a className="library-back" href={viewingReport ? `#/workspace/jobs/${activeJobId}` : '#/workspace'}>
            <span aria-hidden="true">←</span> {viewingReport ? 'Back to research job' : 'Research library'}
          </a>
        ) : (
          <div className="section-heading">
            <h2>Research jobs</h2>
            <span>{jobs.length} saved</span>
          </div>
        )}

        {error && <p role="alert" className="error">{error}</p>}
        {loading ? (
          <p>Loading research jobs…</p>
        ) : activeJobId && !activeJob ? (
          !error && <p className="empty">This research job could not be found.</p>
        ) : jobs.length === 0 ? (
          <p className="empty">No research jobs yet. Create your first one above.</p>
        ) : (
          <div className="workspace-layout workspace-page">
            {!activeJobId && <nav className="workspace-sidebar" aria-label="Research jobs">
              <div className="library-filter">
                <div className="library-search">
                  <label htmlFor="job-filter">Find a research job</label>
                  <input
                    id="job-filter"
                    type="search"
                    value={jobFilter}
                    onChange={(event) => {
                      setJobFilter(event.target.value)
                      setJobPage(1)
                    }}
                    placeholder="Filter by topic"
                  />
                </div>
                <div className="library-status-filters" role="group" aria-label="Filter jobs by status">
                  {statusFilters.map(([status, label]) => (
                    <button
                      key={status}
                      type="button"
                      aria-pressed={activeStatusFilter === status}
                      onClick={() => {
                        setJobStatusFilter(status)
                        setJobPage(1)
                      }}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
              <ul className="library-list">
                {pageItems(visibleJobs, currentJobPage).map((job) => (
                  <li key={job.id}>
                    <a href={`#/workspace/jobs/${job.id}`} title={job.topic}>
                      <span className="library-entry-status" data-status={job.status}>{jobStatusLabel(job)}</span>
                      <span className="library-entry-title">{job.topic}</span>
                      <span className="library-entry-arrow" aria-hidden="true">↗</span>
                    </a>
                  </li>
                ))}
              </ul>
              <ListPagination page={currentJobPage} count={visibleJobs.length} onChange={setJobPage} label="Research jobs pages" />
              {visibleJobs.length === 0 && <p className="library-empty" role="status">No matching jobs.</p>}
            </nav>}
            {activeJob && <ul className="job-list">
              {[activeJob].map((job) => {
              const savedTerms = job.search_terms ?? ''
              const draft = searchTermsDraft?.jobId === job.id ? searchTermsDraft.value : savedTerms
              const hasUnsavedTerms = draft.trim() !== savedTerms
              const workflow = workflowSnapshot?.jobId === job.id ? workflowSnapshot.workflow : null
              const discoveryPending = ['refine_topic', 'review_topic', 'discovery'].includes(workflow?.stage)
              const savingTerms = savingSearchTermsJob !== null
              const searching = searchingJob !== null

              return <li className="job" key={job.id}>
                <header className="job-masthead">
                  <span className="status" data-status={job.status}>{jobStatusLabel(job)}</span>
                  <h1>{job.topic}</h1>
                  {job.research_scope && <p className="search-terms-help">{job.research_scope}</p>}
                </header>
                {!viewingReport && (
                  <JobSettings job={job}
                    onUpdate={(updated) => setJobs((previous) => previous.map((item) => item.id === updated.id ? updated : item))}
                    onDelete={() => {
                      setJobs((previous) => previous.filter((item) => item.id !== job.id))
                      setJobPage(1)
                      window.location.hash = '#/workspace'
                    }} />
                )}
                {!viewingReport && (
                  <ReportPreferences key={job.id} job={job} onSave={(sections) => {
                    setJobs((previous) => previous.map((item) => item.id === job.id
                      ? { ...item, hidden_report_sections: sections } : item))
                  }} />
                )}
                {!viewingReport && !discoveryPending && <form className="create-form job-search-form" onSubmit={(event) => {
                  event.preventDefault()
                  if (hasUnsavedTerms && !savingTerms && !searching) {
                    saveSearchTerms(job, draft.trim())
                  }
                }}>
                  <label htmlFor="paper-search-terms">Paper search terms</label>
                  <div className="form-row">
                    <input
                      id="paper-search-terms"
                      value={draft}
                      onChange={(event) => setSearchTermsDraft({ jobId: job.id, value: event.target.value })}
                      aria-describedby="paper-search-terms-help"
                      maxLength={500}
                      disabled={savingTerms || searching}
                    />
                    <button type="submit" disabled={!hasUnsavedTerms || savingTerms || searching}>
                      {savingSearchTermsJob === job.id ? 'Saving…' : 'Save search terms'}
                    </button>
                    <button
                      type="button"
                      disabled={loadingSavedJob || savingTerms || searching || hasUnsavedTerms}
                      onClick={() => searchPapers(job.id)}
                    >
                      {searchingJob === job.id ? 'Searching…' : 'Find papers'}
                    </button>
                  </div>
                  <p className="search-terms-help" id="paper-search-terms-help" role="status">
                    {hasUnsavedTerms
                      ? 'Save your changes before searching.'
                      : savedTerms ? 'Searching uses the saved terms.' : 'Searching uses the research question.'}
                  </p>
                </form>}
                <div role="status">
                  {emptySearchByJob[job.id] && (
                    <p className="search-terms-help">No papers found. Try two or three key terms, like <strong>solar irradiance forecasting</strong>, or search by a known paper title.</p>
                  )}
                  {broadenedSearchJob === job.id && (
                    <p className="search-terms-help">Papers found using a shorter version of your search terms.</p>
                  )}
                </div>
                {loadingSavedJob && <p className="job-load-status" role="status">Loading saved research…</p>}
                {savedJobError && (
                  <div className="job-load-status">
                    <p role="alert">{savedJobError}</p>
                    <button type="button" onClick={() => {
                      setSavedJobLoad(null)
                      setSavedJobRetry((attempt) => attempt + 1)
                    }}>
                      Retry loading saved research
                    </button>
                  </div>
                )}
                {!loadingSavedJob && papersByJob[job.id] && (
                  <div className="papers">
                    {viewingReport ? (reportByJob[job.id] ? (
                      <section className="summary printable-report saved-report">
                        <div className="report-toolbar">
                          <h4>Research report</h4>
                          <button type="button" onClick={() => window.print()}>
                            Save report as PDF
                          </button>
                        </div>
                        <ReportReview key={reportByJob[job.id]} jobId={job.id} />
                        <ResearchMarkdown>
                          {reportByJob[job.id].replace(/\r?\n(?=\[\d+\] )/g, '\n\n')}
                        </ResearchMarkdown>
                      </section>
                    ) : <p className="report-empty">No report has been generated for this job.</p>) : (
                      <>
                        <div className="section-toolbar">
                          <h4>Saved papers ({papersByJob[job.id].length})</h4>
                          {reportByJob[job.id] && (
                            <a className="report-page-link" href={`#/workspace/jobs/${job.id}/report`}>View saved report</a>
                          )}
                        </div>
                        <WorkflowPanel
                          workflow={workflow}
                          papers={papersByJob[job.id]}
                          canStart={Boolean(selectedPapersByJob[job.id]?.length)}
                          busy={workflowSubmitting}
                          error={workflowError || (workflowLoadError?.jobId === job.id ? workflowLoadError.message : null)}
                          onStart={(resume) => submitWorkflow(job.id, resume ? ':resume' : '')}
                          onContinuePartial={() => submitWorkflow(job.id, ':continue-partial')}
                          onApprove={(draft) => approveGuidedTopic(job.id, draft)}
                        />
                        <div className="paper-selection-actions">
                          <button
                              type="button"
                              disabled={
                                !(selectedPapersByJob[job.id] || []).length ||
                                summarizingJob === job.id
                              }
                              onClick={() => generateSummary(job.id)}
                            >
                              {summarizingJob === job.id ? 'Generating summary…' : 'Generate summary'}
                          </button>
                          <button
                            type="button"
                            disabled={
                              !(selectedPapersByJob[job.id] || []).length ||
                              analyzingJob === job.id || checkingPdf !== null
                            }
                            onClick={() => analyzeGaps(job.id)}
                          >
                          {analyzingJob === job.id ? 'Analyzing…' : 'Analyze research gaps'}
                          </button>
                        </div>
                        {papersByJob[job.id].length === 0 ? (
                          !emptySearchByJob[job.id] && searchingJob !== job.id && <p>No papers saved yet.</p>
                        ) : (
                          <>
                          <ul>
                            {pageItems(papersByJob[job.id], Math.min(paperPage, Math.ceil(papersByJob[job.id].length / itemsPerPage))).map((paper) => {
                              const selected = (selectedPapersByJob[job.id] || []).includes(paper.id)
                              const pdfStatus = paper.pdf_ingestion_status ?? (paper.pdf_url ? 'not_checked' : 'no_pdf')
                              const checking = checkingPdf === paper.id ||
                                (analyzingJob === job.id && selected && pdfStatus === 'not_checked')
                              return (
                              <li key={paper.id}>
                                <label className="paper-choice">
                                  <input
                                    type="checkbox"
                                    checked={selected}
                                    onChange={() => togglePaper(job.id, paper.id)}
                                  />
                                  <strong>{paper.title}</strong>
                                </label>
                                <div className="paper-meta">
                                  <span>{paper.source}</span>
                                  {paper.paper_url && (
                                    <a href={paper.paper_url} target="_blank" rel="noreferrer">View paper</a>
                                  )}
                                </div>
                                <div className="paper-pdf">
                                  <span role="status">
                                    {checking ? 'Checking PDF…' : pdfStatusLabels[pdfStatus]}
                                    {!checking && paper.abstract && (pdfStatus === 'no_pdf' || pdfStatus === 'unavailable') &&
                                      ' · Abstract fallback'}
                                  </span>
                                  {pdfActionLabels[pdfStatus] && (
                                    <button
                                      type="button"
                                      disabled={checkingPdf !== null || analyzingJob === job.id}
                                      onClick={() => checkPaperPdf(job.id, paper.id)}
                                    >
                                      {pdfActionLabels[pdfStatus]}
                                    </button>
                                  )}
                                </div>
                                <div className="paper-disclosures">
                                  {paper.abstract?.trim() && (
                                    <details className="paper-abstract">
                                      <summary>Read abstract</summary>
                                      <div className="paper-abstract-text">
                                        {paper.abstract.trim().split(/\r?\n[ \t]*\r?\n+/).map((paragraph, index) => (
                                          <p key={index}>{paragraph}</p>
                                        ))}
                                      </div>
                                    </details>
                                  )}
                                  <PaperInsights key={job.topic} jobId={job.id} paperId={paper.id} />
                                </div>
                              </li>
                              )
                            })}
                          </ul>
                          <ListPagination page={Math.min(paperPage, Math.ceil(papersByJob[job.id].length / itemsPerPage))} count={papersByJob[job.id].length} onChange={setPaperPage} label="Saved papers pages" />
                          </>
                        )}
                        {(analysisByJob[job.id] || summaryByJob[job.id]) && (
                          <div className="job-results">
                            {analysisByJob[job.id] && (
                              <section className="summary">
                                <h4>Research gaps</h4>
                                {analysisByJob[job.id].gaps.length === 0 ? (
                                  <p>No gaps identified.</p>
                                ) : (
                                  analysisByJob[job.id].gaps.map((gap, index) => (
                                    <div className="gap-review" key={index}>
                                      <strong>{gap.category.replaceAll('_', ' ')}</strong>
                                      <p>{gap.description}</p>
                                      <p className="gap-evidence"><strong>Evidence</strong> {gap.evidence}</p>
                                      {gap.cited_insights?.length > 0 && (
                                        <ul className="gap-citations" aria-label="Cited insights">
                                          {gap.cited_insights.map((insight, index) => (
                                            <li key={`${insight.paper_id}-${index}`}>
                                              <strong>{insight.title}</strong>
                                              <p>{insight.claim}</p>
                                              <blockquote>{insight.evidence_quote}</blockquote>
                                              <EvidenceCitation insight={insight} />
                                            </li>
                                          ))}
                                        </ul>
                                      )}
                                      <p className="gap-review-status">Status: {gap.review_status}</p>
                                      <button type="button" onClick={() => reviewGap(job.id, index, 'approved')}>
                                        Approve
                                      </button>
                                      <button className="gap-reject" type="button" onClick={() => reviewGap(job.id, index, 'rejected')}>
                                        Reject
                                      </button>
                                    </div>
                                  ))
                                )}
                              </section>
                            )}
                            {summaryByJob[job.id] && (
                              <section className="summary">
                                <h4>Research summary</h4>
                                <ResearchMarkdown>{summaryByJob[job.id].summary}</ResearchMarkdown>
                              </section>
                            )}
                            {summaryByJob[job.id] && (
                              <button
                                type="button"
                                disabled={generatingReportJob === job.id}
                                onClick={() => generateReport(job.id)}
                              >
                                {generatingReportJob === job.id ? 'Generating report…' : 'Generate report'}
                              </button>
                            )}
                          </div>
                        )}
                      </>
                    )}
                  </div>
                )}
              </li>
            })}
          </ul>}
        </div>

        )}
      </section>
    </main>
  )
}

export default App