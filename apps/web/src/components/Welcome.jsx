/**
 * First-viewport welcome describing facts-only HDFC scope.
 */
export default function Welcome() {
  return (
    <section className="welcome" aria-labelledby="welcome-heading">
      <div className="welcome-icon" aria-hidden="true">
        <span className="material-symbols-outlined">account_balance</span>
      </div>
      <div className="welcome-body">
        <div className="welcome-top">
          <h2 id="welcome-heading">Institutional Facts Inquiry Engine</h2>
          <span className="welcome-tag">Facts-only scope</span>
        </div>
        <p>
          Ask objective questions about five HDFC Direct Growth schemes —
          expense ratio, exit load, SIP minimum, lock-in, riskometer, benchmark,
          and process details — sourced only from their Groww fund pages. This
          assistant does not give investment advice or compare funds.
        </p>
      </div>
    </section>
  );
}
