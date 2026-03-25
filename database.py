import sqlite3
import secrets
import json
import os
from contextlib import closing

DB_PATH = os.path.join(os.path.dirname(__file__), 'scanref.db')


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _add_column_if_missing(conn, table, column, definition):
    """Add a column to a table if it doesn't already exist."""
    try:
        conn.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
    except sqlite3.OperationalError:
        pass  # column already exists


def init_db():
    with closing(get_db()) as conn:
        # ── Core tables ────────────────────────────────────────────────────────
        conn.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                display_name TEXT NOT NULL,
                handle TEXT,
                social_accounts TEXT DEFAULT '[]',
                consent_given INTEGER DEFAULT 0,
                deleted INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS businesses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                location TEXT NOT NULL,
                address TEXT,
                website TEXT,
                social_accounts TEXT DEFAULT '[]',
                venue_token TEXT UNIQUE NOT NULL,
                claimed_by INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (claimed_by) REFERENCES users(id)
            )
        ''')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS mentions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                influencer_id INTEGER NOT NULL,
                business_id INTEGER NOT NULL,
                token TEXT UNIQUE NOT NULL,
                discount_code TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                campaign_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (influencer_id) REFERENCES users(id),
                FOREIGN KEY (business_id) REFERENCES businesses(id)
            )
        ''')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS campaigns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mention_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                initiated_by INTEGER NOT NULL,
                commission_rate REAL,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                activated_at TIMESTAMP,
                FOREIGN KEY (mention_id) REFERENCES mentions(id),
                FOREIGN KEY (initiated_by) REFERENCES users(id)
            )
        ''')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS scans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mention_id INTEGER NOT NULL,
                source TEXT NOT NULL,
                customer_id INTEGER,
                scanned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                user_agent TEXT,
                FOREIGN KEY (mention_id) REFERENCES mentions(id),
                FOREIGN KEY (customer_id) REFERENCES users(id)
            )
        ''')

        # ── New tables ─────────────────────────────────────────────────────────
        conn.execute('''
            CREATE TABLE IF NOT EXISTS business_claim_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                business_id INTEGER NOT NULL,
                requested_by INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                admin_notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                reviewed_at TIMESTAMP,
                FOREIGN KEY (business_id) REFERENCES businesses(id),
                FOREIGN KEY (requested_by) REFERENCES users(id)
            )
        ''')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS unknown_influencer_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                business_id INTEGER,
                handle_entered TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'self_report',
                customer_id INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (business_id) REFERENCES businesses(id),
                FOREIGN KEY (customer_id) REFERENCES users(id)
            )
        ''')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS blog_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                slug TEXT UNIQUE NOT NULL,
                body TEXT NOT NULL,
                published INTEGER DEFAULT 0,
                author_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (author_id) REFERENCES users(id)
            )
        ''')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS newsletter_drafts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                audience TEXT NOT NULL DEFAULT 'all',
                status TEXT NOT NULL DEFAULT 'draft',
                created_by INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (created_by) REFERENCES users(id)
            )
        ''')

        # ── Migrations: add new columns to existing tables ─────────────────────
        _add_column_if_missing(conn, 'users', 'social_accounts', "TEXT DEFAULT '[]'")
        _add_column_if_missing(conn, 'users', 'consent_given', 'INTEGER DEFAULT 0')
        _add_column_if_missing(conn, 'users', 'deleted', 'INTEGER DEFAULT 0')
        _add_column_if_missing(conn, 'businesses', 'address', 'TEXT')
        _add_column_if_missing(conn, 'businesses', 'website', 'TEXT')
        _add_column_if_missing(conn, 'businesses', 'social_accounts', "TEXT DEFAULT '[]'")

        conn.commit()


# ── Token helpers ──────────────────────────────────────────────────────────────

def generate_unique_token(table, column):
    with closing(get_db()) as conn:
        while True:
            token = secrets.token_urlsafe(12)
            existing = conn.execute(
                f'SELECT id FROM {table} WHERE {column} = ?', (token,)
            ).fetchone()
            if not existing:
                return token


# ── User functions ─────────────────────────────────────────────────────────────

def create_user(email, password_hash, role, display_name, handle=None, consent_given=0):
    with closing(get_db()) as conn:
        conn.execute(
            'INSERT INTO users (email, password_hash, role, display_name, handle, consent_given) VALUES (?, ?, ?, ?, ?, ?)',
            (email.lower(), password_hash, role, display_name, handle, consent_given)
        )
        conn.commit()


def get_user_by_email(email):
    with closing(get_db()) as conn:
        return conn.execute(
            'SELECT * FROM users WHERE email = ? AND deleted = 0', (email.lower(),)
        ).fetchone()


def get_user_by_id(user_id):
    with closing(get_db()) as conn:
        return conn.execute('SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()


def get_all_users(query=None):
    with closing(get_db()) as conn:
        if query:
            return conn.execute(
                "SELECT * FROM users WHERE (display_name LIKE ? OR email LIKE ?) ORDER BY created_at DESC",
                (f'%{query}%', f'%{query}%')
            ).fetchall()
        return conn.execute('SELECT * FROM users ORDER BY created_at DESC').fetchall()


def update_user_settings(user_id, display_name, handle, social_accounts):
    with closing(get_db()) as conn:
        conn.execute(
            'UPDATE users SET display_name = ?, handle = ?, social_accounts = ? WHERE id = ?',
            (display_name, handle, json.dumps(social_accounts), user_id)
        )
        conn.commit()


def gdpr_delete_user(user_id):
    """Anonymise a user's personal data (Right to be Forgotten)."""
    with closing(get_db()) as conn:
        conn.execute('''
            UPDATE users SET
                email = ?,
                display_name = 'Deleted User',
                password_hash = '',
                handle = NULL,
                social_accounts = '[]',
                deleted = 1
            WHERE id = ?
        ''', (f'deleted_{user_id}@scanref.deleted', user_id))
        # Remove customer link from scans (preserves counts, removes personal link)
        conn.execute('UPDATE scans SET customer_id = NULL WHERE customer_id = ?', (user_id,))
        conn.commit()


def gdpr_export_user(user_id):
    """Return all data held about a user as a dictionary (Subject Access Request)."""
    with closing(get_db()) as conn:
        user = conn.execute('SELECT id, email, role, display_name, handle, social_accounts, consent_given, created_at FROM users WHERE id = ?', (user_id,)).fetchone()
        if not user:
            return None

        scans = conn.execute('SELECT id, source, scanned_at FROM scans WHERE customer_id = ?', (user_id,)).fetchall()
        mentions = conn.execute('SELECT id, business_id, token, discount_code, created_at FROM mentions WHERE influencer_id = ?', (user_id,)).fetchall()
        campaigns = conn.execute('SELECT id, status, commission_rate, created_at FROM campaigns WHERE initiated_by = ?', (user_id,)).fetchall()
        claim_requests = conn.execute('SELECT id, business_id, status, created_at FROM business_claim_requests WHERE requested_by = ?', (user_id,)).fetchall()

        return {
            'user': dict(user),
            'scans': [dict(s) for s in scans],
            'mentions': [dict(m) for m in mentions],
            'campaigns': [dict(c) for c in campaigns],
            'claim_requests': [dict(r) for r in claim_requests],
        }


def get_platform_user_counts():
    with closing(get_db()) as conn:
        row = conn.execute('''
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN role = 'influencer' THEN 1 ELSE 0 END) as influencers,
                SUM(CASE WHEN role = 'business' THEN 1 ELSE 0 END) as businesses,
                SUM(CASE WHEN role = 'customer' THEN 1 ELSE 0 END) as customers
            FROM users WHERE deleted = 0
        ''').fetchone()
        return dict(row)


# ── Business functions ─────────────────────────────────────────────────────────

def create_business(name, location, address=None, website=None):
    token = generate_unique_token('businesses', 'venue_token')
    with closing(get_db()) as conn:
        conn.execute(
            'INSERT INTO businesses (name, location, address, website, venue_token) VALUES (?, ?, ?, ?, ?)',
            (name, location, address, website, token)
        )
        conn.commit()
        return conn.execute('SELECT last_insert_rowid()').fetchone()[0]


def get_business_by_id(business_id):
    with closing(get_db()) as conn:
        return conn.execute('SELECT * FROM businesses WHERE id = ?', (business_id,)).fetchone()


def get_business_by_venue_token(token):
    with closing(get_db()) as conn:
        return conn.execute('SELECT * FROM businesses WHERE venue_token = ?', (token,)).fetchone()


def get_business_claimed_by(user_id):
    with closing(get_db()) as conn:
        return conn.execute('SELECT * FROM businesses WHERE claimed_by = ?', (user_id,)).fetchone()


def claim_business(business_id, user_id):
    with closing(get_db()) as conn:
        conn.execute(
            'UPDATE businesses SET claimed_by = ? WHERE id = ? AND claimed_by IS NULL',
            (user_id, business_id)
        )
        conn.commit()


def update_business_settings(business_id, name, location, address, website, social_accounts):
    with closing(get_db()) as conn:
        conn.execute(
            'UPDATE businesses SET name = ?, location = ?, address = ?, website = ?, social_accounts = ? WHERE id = ?',
            (name, location, address, website, json.dumps(social_accounts), business_id)
        )
        conn.commit()


def search_businesses(query):
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT * FROM businesses WHERE name LIKE ? ORDER BY name LIMIT 20",
            (f'%{query}%',)
        ).fetchall()


def get_unclaimed_businesses_with_scans():
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT b.*, COUNT(s.id) as scan_count
            FROM businesses b
            JOIN mentions m ON m.business_id = b.id
            JOIN scans s ON s.mention_id = m.id
            WHERE b.claimed_by IS NULL
            GROUP BY b.id
            ORDER BY scan_count DESC
        ''').fetchall()


# ── Business claim request functions ──────────────────────────────────────────

def create_claim_request(business_id, user_id):
    """Submit a claim request for admin approval."""
    with closing(get_db()) as conn:
        # Don't duplicate pending requests
        existing = conn.execute(
            "SELECT id FROM business_claim_requests WHERE business_id = ? AND requested_by = ? AND status = 'pending'",
            (business_id, user_id)
        ).fetchone()
        if existing:
            return existing['id']
        conn.execute(
            'INSERT INTO business_claim_requests (business_id, requested_by) VALUES (?, ?)',
            (business_id, user_id)
        )
        conn.commit()
        return conn.execute('SELECT last_insert_rowid()').fetchone()[0]


def get_pending_claim_requests():
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT cr.*, b.name as business_name, b.location as business_location,
                   u.display_name as requester_name, u.email as requester_email
            FROM business_claim_requests cr
            JOIN businesses b ON b.id = cr.business_id
            JOIN users u ON u.id = cr.requested_by
            WHERE cr.status = 'pending'
            ORDER BY cr.created_at DESC
        ''').fetchall()


def respond_to_claim_request(request_id, status, admin_notes=None):
    with closing(get_db()) as conn:
        cr = conn.execute('SELECT * FROM business_claim_requests WHERE id = ?', (request_id,)).fetchone()
        if not cr:
            return
        conn.execute(
            "UPDATE business_claim_requests SET status = ?, admin_notes = ?, reviewed_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, admin_notes, request_id)
        )
        if status == 'approved':
            conn.execute(
                'UPDATE businesses SET claimed_by = ? WHERE id = ? AND claimed_by IS NULL',
                (cr['requested_by'], cr['business_id'])
            )
        conn.commit()


# ── Mention functions ──────────────────────────────────────────────────────────

def create_mention(influencer_id, business_id, discount_code):
    token = generate_unique_token('mentions', 'token')
    with closing(get_db()) as conn:
        conn.execute(
            'INSERT INTO mentions (influencer_id, business_id, token, discount_code) VALUES (?, ?, ?, ?)',
            (influencer_id, business_id, token, discount_code.upper())
        )
        conn.commit()
        return conn.execute('SELECT last_insert_rowid()').fetchone()[0]


def get_mention_by_id(mention_id):
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT m.*, u.display_name as influencer_name, u.handle as influencer_handle,
                   u.social_accounts as influencer_socials,
                   b.name as business_name, b.location as business_location,
                   b.claimed_by as business_claimed_by
            FROM mentions m
            JOIN users u ON u.id = m.influencer_id
            JOIN businesses b ON b.id = m.business_id
            WHERE m.id = ?
        ''', (mention_id,)).fetchone()


def get_mention_by_token(token):
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT m.*, u.display_name as influencer_name, u.handle as influencer_handle,
                   u.social_accounts as influencer_socials,
                   b.name as business_name, b.location as business_location,
                   b.claimed_by as business_claimed_by
            FROM mentions m
            JOIN users u ON u.id = m.influencer_id
            JOIN businesses b ON b.id = m.business_id
            WHERE m.token = ?
        ''', (token,)).fetchone()


def get_mentions_by_influencer(influencer_id):
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT m.*, b.name as business_name, b.location as business_location,
                   b.claimed_by as business_claimed_by,
                   COUNT(s.id) as scan_count,
                   SUM(CASE WHEN s.source = 'link' THEN 1 ELSE 0 END) as link_count,
                   SUM(CASE WHEN s.source = 'checkin' THEN 1 ELSE 0 END) as checkin_count,
                   SUM(CASE WHEN s.source = 'self_report' THEN 1 ELSE 0 END) as self_report_count
            FROM mentions m
            JOIN businesses b ON b.id = m.business_id
            LEFT JOIN scans s ON s.mention_id = m.id
            WHERE m.influencer_id = ?
            GROUP BY m.id
            ORDER BY m.created_at DESC
        ''', (influencer_id,)).fetchall()


def get_mentions_by_business(business_id):
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT m.*, u.display_name as influencer_name, u.handle as influencer_handle,
                   u.social_accounts as influencer_socials,
                   COUNT(s.id) as scan_count
            FROM mentions m
            JOIN users u ON u.id = m.influencer_id
            LEFT JOIN scans s ON s.mention_id = m.id
            WHERE m.business_id = ?
            GROUP BY m.id
            ORDER BY scan_count DESC
        ''', (business_id,)).fetchall()


def get_active_influencers_for_business(business_id):
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT u.id, u.display_name, u.handle, m.id as mention_id, m.discount_code
            FROM mentions m
            JOIN users u ON u.id = m.influencer_id
            WHERE m.business_id = ? AND m.status = 'active'
            ORDER BY u.display_name
        ''', (business_id,)).fetchall()


def mention_exists(influencer_id, business_id):
    with closing(get_db()) as conn:
        return conn.execute(
            'SELECT id FROM mentions WHERE influencer_id = ? AND business_id = ?',
            (influencer_id, business_id)
        ).fetchone()


def update_mention_status(mention_id, status):
    with closing(get_db()) as conn:
        conn.execute('UPDATE mentions SET status = ? WHERE id = ?', (status, mention_id))
        conn.commit()


def search_influencers(query):
    """Search influencers by display name or handle."""
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT id, display_name, handle FROM users
            WHERE role = 'influencer' AND deleted = 0
            AND (display_name LIKE ? OR handle LIKE ?)
            ORDER BY display_name LIMIT 20
        ''', (f'%{query}%', f'%{query}%')).fetchall()


def get_mention_for_influencer_and_business(influencer_id, business_id):
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT * FROM mentions WHERE influencer_id = ? AND business_id = ? AND status = 'active'",
            (influencer_id, business_id)
        ).fetchone()


# ── Campaign functions ─────────────────────────────────────────────────────────

def create_campaign(mention_id, initiated_by, commission_rate=None, notes=None):
    with closing(get_db()) as conn:
        conn.execute(
            'INSERT INTO campaigns (mention_id, initiated_by, commission_rate, notes) VALUES (?, ?, ?, ?)',
            (mention_id, initiated_by, commission_rate, notes)
        )
        conn.commit()
        campaign_id = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
        conn.execute('UPDATE mentions SET campaign_id = ? WHERE id = ?', (campaign_id, mention_id))
        conn.commit()
        return campaign_id


def get_campaign_by_id(campaign_id):
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT c.*, m.influencer_id, m.business_id, m.token as mention_token,
                   m.discount_code, u_inf.display_name as influencer_name,
                   b.name as business_name, b.claimed_by as business_claimed_by
            FROM campaigns c
            JOIN mentions m ON m.id = c.mention_id
            JOIN users u_inf ON u_inf.id = m.influencer_id
            JOIN businesses b ON b.id = m.business_id
            WHERE c.id = ?
        ''', (campaign_id,)).fetchone()


def get_campaign_by_mention(mention_id):
    with closing(get_db()) as conn:
        return conn.execute('SELECT * FROM campaigns WHERE mention_id = ?', (mention_id,)).fetchone()


def update_campaign_status(campaign_id, status):
    with closing(get_db()) as conn:
        if status == 'active':
            conn.execute(
                "UPDATE campaigns SET status = ?, activated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (status, campaign_id)
            )
        else:
            conn.execute('UPDATE campaigns SET status = ? WHERE id = ?', (status, campaign_id))
        conn.commit()


def get_pending_campaigns_for_business(business_id):
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT c.*, u.display_name as influencer_name, u.handle as influencer_handle,
                   m.discount_code
            FROM campaigns c
            JOIN mentions m ON m.id = c.mention_id
            JOIN users u ON u.id = m.influencer_id
            JOIN businesses b ON b.id = m.business_id
            WHERE b.claimed_by = ? AND c.status = 'pending' AND c.initiated_by != b.claimed_by
            ORDER BY c.created_at DESC
        ''', (business_id,)).fetchall()


def get_pending_campaigns_for_influencer(influencer_id):
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT c.*, b.name as business_name, b.location as business_location,
                   m.discount_code
            FROM campaigns c
            JOIN mentions m ON m.id = c.mention_id
            JOIN businesses b ON b.id = m.business_id
            WHERE m.influencer_id = ? AND c.status = 'pending' AND c.initiated_by != ?
            ORDER BY c.created_at DESC
        ''', (influencer_id, influencer_id)).fetchall()


# ── Scan functions ─────────────────────────────────────────────────────────────

def record_scan(mention_id, source, customer_id=None, user_agent=None):
    with closing(get_db()) as conn:
        conn.execute(
            'INSERT INTO scans (mention_id, source, customer_id, user_agent) VALUES (?, ?, ?, ?)',
            (mention_id, source, customer_id, user_agent)
        )
        conn.commit()


def get_scan_count(mention_id):
    with closing(get_db()) as conn:
        row = conn.execute('SELECT COUNT(*) as cnt FROM scans WHERE mention_id = ?', (mention_id,)).fetchone()
        return row['cnt']


def get_scan_breakdown(mention_id):
    with closing(get_db()) as conn:
        rows = conn.execute(
            'SELECT source, COUNT(*) as cnt FROM scans WHERE mention_id = ? GROUP BY source',
            (mention_id,)
        ).fetchall()
        return {r['source']: r['cnt'] for r in rows}


def get_scans_for_customer(customer_id):
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT s.*, m.discount_code, u.display_name as influencer_name,
                   b.name as business_name, b.location as business_location
            FROM scans s
            JOIN mentions m ON m.id = s.mention_id
            JOIN users u ON u.id = m.influencer_id
            JOIN businesses b ON b.id = m.business_id
            WHERE s.customer_id = ?
            ORDER BY s.scanned_at DESC
        ''', (customer_id,)).fetchall()


def get_total_scans_for_influencer(influencer_id):
    with closing(get_db()) as conn:
        row = conn.execute('''
            SELECT COUNT(s.id) as cnt FROM scans s
            JOIN mentions m ON m.id = s.mention_id
            WHERE m.influencer_id = ?
        ''', (influencer_id,)).fetchone()
        return row['cnt']


def get_total_scans_for_business(business_id):
    with closing(get_db()) as conn:
        row = conn.execute('''
            SELECT COUNT(s.id) as cnt FROM scans s
            JOIN mentions m ON m.id = s.mention_id
            WHERE m.business_id = ?
        ''', (business_id,)).fetchone()
        return row['cnt']


def get_platform_scan_total():
    with closing(get_db()) as conn:
        return conn.execute('SELECT COUNT(*) as cnt FROM scans').fetchone()['cnt']


# ── Unknown influencer reports ─────────────────────────────────────────────────

def report_unknown_influencer(handle_entered, business_id=None, customer_id=None, source='self_report'):
    with closing(get_db()) as conn:
        conn.execute(
            'INSERT INTO unknown_influencer_reports (business_id, handle_entered, source, customer_id) VALUES (?, ?, ?, ?)',
            (business_id, handle_entered.strip(), source, customer_id)
        )
        conn.commit()


def get_unknown_influencer_reports():
    with closing(get_db()) as conn:
        return conn.execute('''
            SELECT r.*, b.name as business_name
            FROM unknown_influencer_reports r
            LEFT JOIN businesses b ON b.id = r.business_id
            ORDER BY r.created_at DESC
        ''').fetchall()


# ── Blog functions ─────────────────────────────────────────────────────────────

def _slugify(title):
    import re
    slug = title.lower().strip()
    slug = re.sub(r'[^\w\s-]', '', slug)
    slug = re.sub(r'[\s_-]+', '-', slug)
    slug = slug.strip('-')
    return slug


def create_blog_post(title, body, author_id, published=0):
    base_slug = _slugify(title)
    slug = base_slug
    with closing(get_db()) as conn:
        # Ensure slug is unique
        counter = 1
        while conn.execute('SELECT id FROM blog_posts WHERE slug = ?', (slug,)).fetchone():
            slug = f'{base_slug}-{counter}'
            counter += 1
        conn.execute(
            'INSERT INTO blog_posts (title, slug, body, published, author_id) VALUES (?, ?, ?, ?, ?)',
            (title, slug, body, published, author_id)
        )
        conn.commit()
        return conn.execute('SELECT last_insert_rowid()').fetchone()[0]


def get_all_blog_posts(published_only=False):
    with closing(get_db()) as conn:
        if published_only:
            return conn.execute(
                'SELECT * FROM blog_posts WHERE published = 1 ORDER BY created_at DESC'
            ).fetchall()
        return conn.execute('SELECT * FROM blog_posts ORDER BY created_at DESC').fetchall()


def get_blog_post_by_id(post_id):
    with closing(get_db()) as conn:
        return conn.execute('SELECT * FROM blog_posts WHERE id = ?', (post_id,)).fetchone()


def get_blog_post_by_slug(slug):
    with closing(get_db()) as conn:
        return conn.execute('SELECT * FROM blog_posts WHERE slug = ? AND published = 1', (slug,)).fetchone()


def update_blog_post(post_id, title, body, published):
    with closing(get_db()) as conn:
        conn.execute(
            'UPDATE blog_posts SET title = ?, body = ?, published = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
            (title, body, published, post_id)
        )
        conn.commit()


def delete_blog_post(post_id):
    with closing(get_db()) as conn:
        conn.execute('DELETE FROM blog_posts WHERE id = ?', (post_id,))
        conn.commit()


# ── Newsletter functions ───────────────────────────────────────────────────────

def create_newsletter_draft(subject, body, audience, created_by):
    with closing(get_db()) as conn:
        conn.execute(
            'INSERT INTO newsletter_drafts (subject, body, audience, created_by) VALUES (?, ?, ?, ?)',
            (subject, body, audience, created_by)
        )
        conn.commit()
        return conn.execute('SELECT last_insert_rowid()').fetchone()[0]


def get_all_newsletter_drafts():
    with closing(get_db()) as conn:
        return conn.execute('SELECT * FROM newsletter_drafts ORDER BY created_at DESC').fetchall()


def get_newsletter_draft_by_id(draft_id):
    with closing(get_db()) as conn:
        return conn.execute('SELECT * FROM newsletter_drafts WHERE id = ?', (draft_id,)).fetchone()


def delete_newsletter_draft(draft_id):
    with closing(get_db()) as conn:
        conn.execute('DELETE FROM newsletter_drafts WHERE id = ?', (draft_id,))
        conn.commit()
