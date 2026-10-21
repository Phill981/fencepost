// See https://svelte.dev/docs/kit/types#app.d.ts
declare global {
	namespace App {
		// interface Error {}
		// interface Locals {}
		// interface PageData {}
		// interface PageState {}
		// interface Platform {}
	}

	/** vite.config.ts: PUBLIC_SITE_URL / PUBLIC_APP_URL / PUBLIC_ADMIN_URL at build time. */
	const __FP_BUILD_HOSTS__: { site: string; app: string; admin: string };
	const __FP_BUILD_CSP_CONNECT__: string[];
}

export {};
