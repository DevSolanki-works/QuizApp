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
 * Upsert (insert-or-update) a player's coins and trophies.
 * Called at the end of every game from the GAME_OVER handler.
 * Safe to call multiple times — always updates, never duplicates.
 *
 * @param {string} googleId   - The player's Google sub (unique ID)
 * @param {string} name       - Display name shown on leaderboard
 * @param {number} coins      - Current coin balance
 * @param {number} trophies   - Current trophy count
 */
async function lbUpsertPlayer(googleId, name, coins, trophies) {
  const db = _initSupabase();
  if (!db) throw new Error('Supabase not available');
  const { error } = await db.from('leaderboard').upsert({
    google_id:    googleId,
    display_name: name,
    coins:        Number(coins)    || 0,
    trophies:     Number(trophies) || 0,
    updated_at:   new Date().toISOString(),
  }, { onConflict: 'google_id' });
  if (error) throw new Error(error.message || 'Leaderboard upsert failed');
  return true;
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
  const { data, error } = await db
    .from('leaderboard')
    .select('coins, trophies, display_name')
    .eq('google_id', googleId)
    .single();
  if (error) {
    if (error.code !== 'PGRST116') { // PGRST116 is "no rows found"
      console.error('[Supabase] Profile fetch failed:', error.message);
    }
    return null;
  }
  return data;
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

/**
 * Give the database a signed-in session for this Google login, so it can tell
 * whose leaderboard row is being saved. Returns the access token, or null.
 */
async function supabaseSignIn(googleCredential) {
  try {
    const { data, error } = await _initSupabase().auth.signInWithIdToken({
      provider: 'google',
      token   : googleCredential,
    });
    if (error) throw error;
    return data.session.access_token;
  } catch (e) {
    console.warn('[Auth] Supabase sign-in failed, scores will not be saved:', e);
    return null;
  }
}

// Expose globally so all screen files can call them without imports
window.lbUpsertPlayer  = lbUpsertPlayer;
window.lbFetchProfile  = lbFetchProfile;
window.lbFetch         = lbFetch;
window.lbFetchDonors   = lbFetchDonors;
window.donationSubmit  = donationSubmit;
window._initSupabase   = _initSupabase;
window.getPlayTicket   = getPlayTicket;
window.supabaseSignIn  = supabaseSignIn;
