export default function Pricing() {
  return (
    <main className="page post">
      <h1>Pricing</h1>
      <p className="lead">A page outside <code>/blog</code> and <code>/docs</code>, so the site default of the policy applies here.</p>
      <div className="products">
        {["Starter", "Growth", "Scale"].map((n, i) => (
          <div className="product" key={n}><strong>{n}</strong><div className="price">€{[19, 49, 149][i]} / month</div></div>
        ))}
      </div>
    </main>
  );
}
