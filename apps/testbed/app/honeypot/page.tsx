export default function Honeypot() {
  return (
    <main className="page post">
      <h1>This is a honeypot</h1>
      <p className="lead">You requested <code>/wp-login.php</code>, a path this site never links to.</p>
      <p>
        The decision API keeps an embedded list of such paths (<code>/wp-login.php</code>, <code>/wp-admin/*</code>, <code>/.env</code>, <code>/.git/*</code>, <code>/xmlrpc.php</code>, …; a site policy can add its own under <code>honeypots</code>). Hitting one adds +40 to the request&apos;s automation score, and the address stays tainted (+20 on every request) for an hour. The middleware saw the original path; a Next.js rewrite then served this page. Check the console for the two decisions the honeypot button produced.
      </p>
    </main>
  );
}
