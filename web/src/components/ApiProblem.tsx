export function ApiProblem({ error }: { error: unknown }) {
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div className="card border-amber-300 bg-amber-50 text-sm text-amber-900">
      The TransitIQ API could not answer right now ({message}). Is the <code>api</code> service
      running?
    </div>
  );
}
