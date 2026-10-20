/** Two letters for the avatar: first + last name, else the display name, else the email. */
export function initials(
	me: {
		first_name?: string | null;
		last_name?: string | null;
		name?: string | null;
		email?: string | null;
	} | null
): string {
	const first = me?.first_name?.trim();
	const last = me?.last_name?.trim();
	if (first && last) return (first[0] + last[0]).toUpperCase();
	const src = me?.name?.trim() || me?.email?.trim() || '';
	if (!src) return '?';
	const parts = src.split(/[\s@._-]+/).filter(Boolean);
	return (parts.length > 1 ? parts[0][0] + parts[1][0] : src.slice(0, 2)).toUpperCase();
}
