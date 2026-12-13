// Overwritten at deploy time when hosting frontend separately (e.g. Cloudflare Pages env UEC_API_BASE).
// Supports a single URL, a comma-separated list in UEC_API_BASE, or an array in UEC_API_BASES.
window.UEC_API_BASE = window.UEC_API_BASE || '';
window.UEC_API_BASES = window.UEC_API_BASES || [];
// Load-balancing strategy across multiple backends: 'latency' | 'round-robin' | 'failover'
window.UEC_LB_STRATEGY = window.UEC_LB_STRATEGY || 'latency';
