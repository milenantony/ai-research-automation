const steps = [
  {
    title: 'Start with a question',
    description: 'Enter a topic in the workspace and choose Start guided workflow. Edit the suggested question, keywords, and scope before approving the search.',
  },
  {
    title: 'Find papers with keywords',
    description: 'Save a short set of keywords and click Find papers. If a search is too narrow, PaperX can try a shorter query. You can change search terms and run another search without changing the question.',
  },
  {
    title: 'Check a paper and save insights',
    description: 'Open an abstract to see whether a paper is relevant. Use Check PDF to look for full text, then open Paper insights. PaperX stores useful claims and the quotes used to support them. Retry one paper if needed.',
  },
  {
    title: 'Select papers and review gaps',
    description: 'Select the papers to analyze. Review the proposed gaps before continuing. If a paper still fails after retries, you can retry it or continue with the papers that have verified insights.',
  },
  {
    title: 'Review the draft and save a PDF',
    description: 'Choose optional sections under Report preferences, then generate a draft. Open View saved report to approve it or leave feedback. Use Save report as PDF to export the draft.',
  },
]

export default function ResearchGuide() {
  return (
    <main className="home research-guide">
      <header className="home-nav">
        <a className="brand" href="#home"><span className="brand-mark" aria-hidden="true">X</span>PaperX</a>
        <nav aria-label="Guide navigation"><a href="#home">Home</a></nav>
        <a className="home-action home-action-secondary" href="#/workspace">Open workspace</a>
      </header>

      <section className="home-hero guide-hero">
        <div>
          <h1>How to use PaperX</h1>
          <p>Start with a research question. Find papers, compare what they did, and make a report that lets you trace the evidence back to the source.</p>
          <a className="home-action" href="#/workspace">Start a research job</a>
        </div>
        <img className="home-image" src={import.meta.env.BASE_URL + 'paperx-research-notes.webp'}
          alt="Open research notebook beside a stack of academic papers" width="1200" height="900" />
      </section>

      <section className="guide-section" aria-labelledby="guide-flow-title">
        <h2 id="guide-flow-title">From question to report</h2>
        <ol className="guide-flow">
          {steps.map((step) => (
            <li key={step.title}>
              <div>
                <h3>{step.title}</h3>
                <p>{step.description}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>

      <section className="guide-section guide-example" aria-labelledby="guide-example-title">
        <h2 id="guide-example-title">Try this example</h2>
        <dl>
          <div><dt>Topic</dt><dd>Solar energy</dd></div>
          <div><dt>Research question</dt><dd>How do satellite and ground-station models compare for short-term solar irradiance forecasting?</dd></div>
          <div><dt>Search keywords</dt><dd><code>solar irradiance forecasting</code></dd></div>
          <div><dt>Second search</dt><dd><code>solar forecasting ground stations</code></dd></div>
        </dl>
        <p>The question guides your analysis. Keywords help you find sources. Begin with two or three important concepts, then add a detail to find a particular method or dataset.</p>
      </section>

      <section className="guide-section" aria-labelledby="guide-results-title">
        <h2 id="guide-results-title">What you get</h2>
        <dl className="guide-results">
          <div>
            <dt>A source list you can revisit</dt>
            <dd>Search arXiv and Semantic Scholar, read abstracts, and keep promising papers in the same research job.</dd>
          </div>
          <div>
            <dt>Insights you can check</dt>
            <dd>See the quote behind each saved insight. A PDF citation opens the relevant page when full text is available. Otherwise, an abstract citation identifies the source.</dd>
          </div>
          <div>
            <dt>A comparison using your selected papers</dt>
            <dd>See findings grouped by theme and methods side by side. Reports show where saved evidence is missing.</dd>
          </div>
        </dl>
      </section>

      <section className="guide-section" aria-labelledby="guide-faq-title">
        <h2 id="guide-faq-title">Common questions</h2>
        <details className="home-faq">
          <summary>What if no papers are found?</summary>
          <p>Try fewer words, swap a term for a common synonym, or search a paper title. For example, try <code>solar irradiance forecasting</code> before adding a location, dataset, or model name.</p>
        </details>
        <details className="home-faq">
          <summary>What happens when I request revisions?</summary>
          <p>PaperX marks the draft as needing changes and saves your note. Update your sources, insights, or gap decisions in the job, then generate a new draft. Your note carries forward so you can check it during the next review.</p>
        </details>
        <details className="home-faq">
          <summary>Should I edit or delete a job?</summary>
          <p>Edit the question before analysis if the focus is changing. Once you have results, start a new job for a different question. You can edit search terms whenever you want to find more sources. Delete a job when you no longer need its saved work.</p>
        </details>
        <details className="home-faq">
          <summary>How much should I trust the report?</summary>
          <p>Use the quotes and page links to check important claims. A proposed gap describes what the selected evidence suggests. More papers may change that conclusion.</p>
        </details>
      </section>
    </main>
  )
}
