/**
 * Three clickable example questions that seed a user message.
 */
export default function ExampleQuestions({ questions, onSelect, disabled }) {
  if (!questions?.length) return null;

  return (
    <section className="examples" aria-labelledby="examples-label">
      <p id="examples-label" className="examples-label">
        Suggested inquiries
      </p>
      <ul className="example-list">
        {questions.slice(0, 3).map((q) => (
          <li key={q}>
            <button
              type="button"
              className="example-btn"
              disabled={disabled}
              onClick={() => onSelect(q)}
            >
              {q}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
