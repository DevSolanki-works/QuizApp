/**
 * supabase-client.js — Shared Supabase connection for Forge
 *
 * Uses the lightweight REST+realtime client loaded from CDN.
 * The anon key is safe here — Row Level Security on the database
 * ensures it can only read public data and write its own rows.
 *
 * HOW TO USE FROM ANY SCREEN:
 *   const { data, error } = await Supabase.from('leaderboard').select('*');
 */

const SUPABASE_URL = 'https://ffstsbwkianjcjpqvmtv.supabase.co';
const SUPABASE_ANON_KEY = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImZmc3RzYndraWFuamNqcHF2bXR2Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODA1NTczMzYsImV4cCI6MjA5NjEzMzMzNn0.G04L8E8TD_C8GWyEBXf5eBWjvcIXXlF8WtlEVkmBhwo';

// window.Supabase is set by the CDN script loaded in index.html.
// This module just re-exports the configured client as a global.
function _initSupabase() {
  if (window._forgeSupabase) return window._forgeSupabase;
  if (!window.supabase) {
    console.warn('[Supabase] SDK not loaded yet — ensure CDN script is in index.html');
    return null;
  }
  window._forgeSupabase = window.supabase.createClient(SUPABASE_URL, SUPABASE_ANON_KEY);
  return window._forgeSupabase;
}

// ── Public API ────────────────────────────────────────────────────────────────

/**
 * Create a player's leaderboard row, or update the name on it.
 * The database replaces every balance sent here with the real one the server
 * keeps, so the numbers only matter to callers as a sanity check.
 * Safe to call multiple times — always updates, never duplicates.
 *
 * @param {string} googleId   - The player's Google sub (unique ID)
 * @param {string} name       - Display name shown on leaderboard
 * @param {number} coins      - Current coin balance
 * @param {number} trophies   - Current trophy count
 * @param {object} tickets    - Optional file-backed generation ticket state
 */
async function lbUpsertPlayer(googleId, name, coins, trophies, tickets = null) {
  const db = _initSupabase();
  if (!db) throw new Error('Supabase not available');
  const coinValue = Number(coins);
  const trophyValue = Number(trophies);
  if (!Number.isFinite(coinValue) || !Number.isFinite(trophyValue)) {
    throw new Error('Refusing to upsert invalid economy values');
  }
  const payload = {
    google_id:    googleId,
    display_name: name || 'PLAYER',
    coins:        coinValue,
    trophies:     trophyValue,
    updated_at:   new Date().toISOString(),
  };
  if (tickets) {
    payload.tickets_today = Number(tickets.tickets_today) || 0;
    payload.ad_tickets_used_today = Number(tickets.ad_tickets_used_today) || 0;
    payload.last_ticket_date = tickets.last_ticket_date || '';
  }
  let { error } = await db.from('leaderboard').upsert(payload, { onConflict: 'google_id' });
  // Ticket mirror columns may not exist until the Supabase migration is applied.
  if (error && tickets && /column .* does not exist/i.test(error.message || '')) {
    delete payload.tickets_today;
    delete payload.ad_tickets_used_today;
    delete payload.last_ticket_date;
    ({ error } = await db.from('leaderboard').upsert(payload, { onConflict: 'google_id' }));
  }
  if (error) throw new Error(error.message || 'Leaderboard upsert failed');
  return true;
}

/**
 * Create a new player's row. Leaves an existing one alone, so a profile that
 * only failed to load keeps its name. The database sets the balances.
 */
async function lbCreatePlayer(googleId, name) {
  const db = _initSupabase();
  if (!db) throw new Error('Supabase not available');
  const { error } = await db.from('leaderboard').upsert(
    { google_id: googleId, display_name: name, coins: 200, trophies: 50, updated_at: new Date().toISOString() },
    { onConflict: 'google_id', ignoreDuplicates: true });
  if (error) throw new Error(error.message || 'Leaderboard insert failed');
}

/** Change the name on a player's own row. */
async function lbRename(googleId, name) {
  const db = _initSupabase();
  if (!db) throw new Error('Supabase not available');
  const { data, error } = await db.from('leaderboard')
    .update({ display_name: name, updated_at: new Date().toISOString() })
    .eq('google_id', googleId).select('google_id');
  if (error) throw new Error(error.message || 'Rename failed');
  if (!data?.length) throw new Error('Rename changed no row');  // signed out, or not theirs
}

/**
 * Fetch a single player's profile from the leaderboard.
 * Used on page load to sync coins/trophies across devices.
 *
 * @param {string} googleId - The player's unique Google ID
 */
async function lbFetchProfile(googleId) {
  const db = _initSupabase();
  if (!db) return null;

  // Core economy columns — always required for sign-in and gameplay sync.
  const { data, error } = await db
    .from('leaderboard')
    .select('coins, trophies, display_name, last_reward_date, reward_day')
    .eq('google_id', googleId)
    .maybeSingle();

  if (error) {
    console.error('[Supabase] Profile fetch failed:', error.message);
    return null;
  }
  if (!data) return null;

  // Ticket mirror columns are optional until migration 202606300001 is applied.
  const { data: ticketRow, error: ticketErr } = await db
    .from('leaderboard')
    .select('tickets_today, ad_tickets_used_today, last_ticket_date, reward_cycle_completed')
    .eq('google_id', googleId)
    .maybeSingle();
  if (!ticketErr && ticketRow) Object.assign(data, ticketRow);

  return data;
}

/**
 * Permanently delete a player's row from the Supabase leaderboard mirror.
 * Called as part of full account deletion, after the backend file-backed
 * profile (coins/trophies/tickets) has already been removed.
 *
 * @param {string} googleId - The player's unique Google ID
 */
async function lbDeleteProfile(googleId) {
  const db = _initSupabase();
  if (!db) throw new Error('Supabase not available');
  const { error } = await db.from('leaderboard').delete().eq('google_id', googleId);
  if (error) throw new Error(error.message || 'Leaderboard delete failed');
  return true;
}

/**
 * Fetch the top N players sorted by a given column.
 * Returns an array of row objects, or [] on error.
 *
 * @param {'coins'|'trophies'} column - Sort column
 * @param {number} limit              - Max rows to return
 */
async function lbFetch(column = 'coins', limit = 50) {
  const db = _initSupabase();
  if (!db) return [];
  const { data, error } = await db
    .from('leaderboard')
    .select('display_name, coins, trophies, updated_at')
    .order(column, { ascending: false })
    .limit(limit);
  if (error) { console.error('[Supabase] Leaderboard fetch failed:', error.message); return []; }
  return data || [];
}

/**
 * Fetch the donor leaderboard (approved donations only, summed per person).
 * Returns an array sorted by total_donated desc.
 */
async function lbFetchDonors(limit = 50) {
  const db = _initSupabase();
  if (!db) return [];
  const { data, error } = await db
    .from('donor_leaderboard')
    .select('display_name, total_donated, donation_count, last_donated_at')
    .limit(limit);
  if (error) { console.error('[Supabase] Donor fetch failed:', error.message); return []; }
  return data || [];
}

/**
 * Submit a donation claim for manual verification.
 * Status starts as 'pending' — you approve in the Supabase dashboard.
 *
 * @param {string} displayName - Claimant's in-game name
 * @param {string} googleId    - Their Google ID (optional but links to profile)
 * @param {number} amountInr   - Amount they claim to have paid
 * @param {string} upiTxnId    - UPI / GPay reference number
 */
async function donationSubmit(displayName, googleId, amountInr, upiTxnId) {
  const db = _initSupabase();
  if (!db) throw new Error('Supabase not available');
  const { error } = await db.from('donations').insert({
    display_name: displayName,
    google_id:    googleId || null,
    amount_inr:   Number(amountInr),
    upi_txn_id:   upiTxnId.trim(),
  });
  if (error) {
    // Unique constraint on upi_txn_id catches duplicate submissions
    if (error.code === '23505') throw new Error('DUPLICATE');
    throw new Error(error.message);
  }
}

/**
 * Signed proof of account for the game sockets, or '' when there is none
 * (guest, offline, or a server that doesn't issue them). A WebSocket can't
 * carry the sign-in token itself, so the server swaps it for this.
 */
let _playTicket = null;

async function getPlayTicket(userId) {
  if (!userId) return '';
  if (_playTicket?.userId === userId && Date.now() < _playTicket.goodUntil) return _playTicket.value;
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), 5000);
  try {
    // getSession() also renews an expired sign-in, which State.user may still hold.
    const { data } = await _initSupabase().auth.getSession();
    if (!data?.session) return '';
    const r = await fetch(`${API_BASE}/play-ticket`, {
      method : 'POST',
      headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${data.session.access_token}` },
      body   : JSON.stringify({ user_id: userId }),
      signal : abort.signal,
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const { ticket, expires_in } = await r.json();
    // Reused until shortly before it runs out, so a mid-game reconnect is instant.
    _playTicket = { userId, value: ticket, goodUntil: Date.now() + (expires_in - 300) * 1000 };
    return ticket;
  } catch (e) {
    console.warn('[Auth] No play ticket:', e);
    return '';
  } finally {
    clearTimeout(timer);
  }
}

// Expose globally so all screen files can call them without imports
window.lbUpsertPlayer  = lbUpsertPlayer;
window.lbFetchProfile  = lbFetchProfile;
window.lbFetch         = lbFetch;
window.lbFetchDonors   = lbFetchDonors;
window.donationSubmit  = donationSubmit;
window._initSupabase   = _initSupabase;
window.lbDeleteProfile = lbDeleteProfile;
window.getPlayTicket   = getPlayTicket;
