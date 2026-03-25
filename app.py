import os
import json
import secrets
import qrcode
from io import BytesIO
from flask import (Flask, render_template, request, redirect, url_for,
                   flash, session, send_file, abort, jsonify)
from flask_login import (LoginManager, UserMixin, login_user, logout_user,
                         login_required, current_user)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix
from dotenv import load_dotenv
import database

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-only-insecure-key')
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

BASE_URL = os.environ.get('BASE_URL', 'http://localhost:5000')

# ── Flask-Login ────────────────────────────────────────────────────────────────

login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please sign in to continue.'


class User(UserMixin):
    def __init__(self, row):
        self.id = row['id']
        self.email = row['email']
        self.role = row['role']
        self.display_name = row['display_name']
        self.handle = row['handle']


@login_manager.user_loader
def load_user(user_id):
    row = database.get_user_by_id(int(user_id))
    return User(row) if row else None


database.init_db()


# ── CSRF helpers ───────────────────────────────────────────────────────────────

def generate_csrf_token():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(32)
    return session['csrf_token']


def validate_csrf():
    token = session.get('csrf_token')
    form_token = request.form.get('csrf_token')
    if not token or token != form_token:
        flash('Form submission was invalid. Please try again.')
        return False
    return True


app.jinja_env.globals['csrf_token'] = generate_csrf_token
app.jinja_env.filters['from_json'] = lambda s: json.loads(s) if s else []


# ── QR code helper ─────────────────────────────────────────────────────────────

def generate_qr_image(url):
    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color='black', back_color='white')
    buf = BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return buf


# ── Role decorators ────────────────────────────────────────────────────────────

def role_required(*roles):
    from functools import wraps
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not current_user.is_authenticated or current_user.role not in roles:
                abort(403)
            return f(*args, **kwargs)
        return decorated
    return decorator


def influencer_required(f):
    return role_required('influencer')(f)

def business_required(f):
    return role_required('business')(f)

def customer_required(f):
    return role_required('customer')(f)

def admin_required(f):
    return role_required('admin')(f)


# ── Dashboard redirect helper ──────────────────────────────────────────────────

def _dashboard_url():
    if current_user.is_authenticated:
        role_map = {
            'influencer': 'influencer_dashboard',
            'business': 'business_dashboard',
            'customer': 'customer_dashboard',
            'admin': 'admin_dashboard',
        }
        endpoint = role_map.get(current_user.role)
        if endpoint:
            return url_for(endpoint)
    return url_for('home')


# ── Public routes ──────────────────────────────────────────────────────────────

@app.route('/')
def home():
    return render_template('home.html')


@app.route('/privacy')
def privacy():
    return render_template('privacy.html')


@app.route('/blog')
def blog_list():
    posts = database.get_all_blog_posts(published_only=True)
    return render_template('blog_list.html', posts=posts)


@app.route('/blog/<slug>')
def blog_post(slug):
    post = database.get_blog_post_by_slug(slug)
    if not post:
        abort(404)
    return render_template('blog_post.html', post=post)


@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(_dashboard_url())

    role = request.args.get('role', request.form.get('role', ''))

    if request.method == 'POST':
        if not validate_csrf():
            return redirect(url_for('register', role=role))

        role = request.form.get('role', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()
        display_name = request.form.get('display_name', '').strip()
        handle = request.form.get('handle', '').strip() or None
        consent = request.form.get('consent_given')

        if role not in ('influencer', 'business', 'customer'):
            flash('Please select a valid account type.')
            return redirect(url_for('register'))

        if not email or not password or not display_name:
            flash('Please fill in all required fields.')
            return redirect(url_for('register', role=role))

        if len(password) < 8:
            flash('Password must be at least 8 characters.')
            return redirect(url_for('register', role=role))

        if not consent:
            flash('You must agree to the Privacy Policy to create an account.')
            return redirect(url_for('register', role=role))

        if database.get_user_by_email(email):
            flash('An account with that email already exists.')
            return redirect(url_for('register', role=role))

        password_hash = generate_password_hash(password)
        database.create_user(email, password_hash, role, display_name, handle, consent_given=1)
        user_row = database.get_user_by_email(email)
        user = User(user_row)

        if role == 'business':
            location = request.form.get('location', '').strip()
            address = request.form.get('address', '').strip() or None
            website = request.form.get('website', '').strip() or None
            business_id = database.create_business(display_name, location or 'Unknown', address, website)
            database.claim_business(business_id, user.id)

        login_user(user)
        flash(f'Welcome to ScanRef, {display_name}!')
        return redirect(_dashboard_url())

    return render_template('register.html', role=role)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(_dashboard_url())

    if request.method == 'POST':
        if not validate_csrf():
            return redirect(url_for('login'))

        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()
        user_row = database.get_user_by_email(email)

        if not user_row or not check_password_hash(user_row['password_hash'], password):
            flash('Incorrect email or password.')
            return redirect(url_for('login'))

        login_user(User(user_row))
        next_page = request.args.get('next')
        return redirect(next_page or _dashboard_url())

    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('home'))


# ── Referral landing page ──────────────────────────────────────────────────────

@app.route('/r/<token>')
def referral(token):
    mention = database.get_mention_by_token(token)
    if not mention:
        abort(404)

    customer_id = current_user.id if current_user.is_authenticated and current_user.role == 'customer' else None
    database.record_scan(
        mention_id=mention['id'],
        source='link',
        customer_id=customer_id,
        user_agent=request.headers.get('User-Agent')
    )
    is_registered = mention['business_claimed_by'] is not None
    socials = json.loads(mention['influencer_socials'] or '[]')
    return render_template('referral.html', mention=mention, is_registered=is_registered, socials=socials)


# ── In-store venue QR check-in ─────────────────────────────────────────────────

@app.route('/v/<venue_token>', methods=['GET', 'POST'])
def venue_checkin(venue_token):
    business = database.get_business_by_venue_token(venue_token)
    if not business:
        abort(404)

    influencers = database.get_active_influencers_for_business(business['id'])

    if request.method == 'POST':
        mention_id = request.form.get('mention_id', type=int)
        if not mention_id:
            flash('Please select who recommended you.')
            return render_template('checkin.html', business=business, influencers=influencers)

        mention = database.get_mention_by_id(mention_id)
        if not mention or mention['business_id'] != business['id']:
            abort(400)

        customer_id = current_user.id if current_user.is_authenticated and current_user.role == 'customer' else None
        database.record_scan(mention_id=mention_id, source='checkin',
                             customer_id=customer_id, user_agent=request.headers.get('User-Agent'))
        return render_template('referral.html', mention=mention, is_registered=True, from_checkin=True, socials=[])

    return render_template('checkin.html', business=business, influencers=influencers)


# ── Self-reported check-in ─────────────────────────────────────────────────────

@app.route('/checkin', methods=['GET', 'POST'])
def self_checkin():
    businesses = []
    influencers = []
    all_influencers = []
    selected_business = None
    query = ''
    inf_query = ''

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'search':
            query = request.form.get('query', '').strip()
            if query:
                businesses = database.search_businesses(query)

        elif action == 'select_business':
            business_id = request.form.get('business_id', type=int)
            selected_business = database.get_business_by_id(business_id)
            if selected_business:
                influencers = database.get_active_influencers_for_business(business_id)

        elif action == 'search_influencer':
            business_id = request.form.get('business_id', type=int)
            selected_business = database.get_business_by_id(business_id)
            inf_query = request.form.get('inf_query', '').strip()
            influencers = database.get_active_influencers_for_business(business_id) if selected_business else []
            if inf_query:
                all_influencers = database.search_influencers(inf_query)

        elif action == 'confirm':
            if not validate_csrf():
                return redirect(url_for('self_checkin'))
            mention_id = request.form.get('mention_id', type=int)
            if not mention_id:
                flash('Please select an influencer.')
                return redirect(url_for('self_checkin'))
            mention = database.get_mention_by_id(mention_id)
            if not mention:
                abort(400)
            customer_id = current_user.id if current_user.is_authenticated and current_user.role == 'customer' else None
            database.record_scan(mention_id=mention_id, source='self_report',
                                 customer_id=customer_id, user_agent=request.headers.get('User-Agent'))
            is_registered = mention['business_claimed_by'] is not None
            return render_template('referral.html', mention=mention, is_registered=is_registered, from_checkin=True, socials=[])

        elif action == 'confirm_unknown':
            if not validate_csrf():
                return redirect(url_for('self_checkin'))
            handle = request.form.get('unknown_handle', '').strip()
            business_id = request.form.get('business_id', type=int) or None
            if handle:
                customer_id = current_user.id if current_user.is_authenticated and current_user.role == 'customer' else None
                database.report_unknown_influencer(handle, business_id, customer_id, source='self_report')
                flash(f'Thank you — we have noted that @{handle} sent you here. Our team will review this.')
                return redirect(url_for('self_checkin'))

    return render_template('self_checkin.html',
                           businesses=businesses, influencers=influencers,
                           all_influencers=all_influencers,
                           selected_business=selected_business,
                           query=query, inf_query=inf_query)


# ── Influencer routes ──────────────────────────────────────────────────────────

@app.route('/influencer/dashboard')
@login_required
@influencer_required
def influencer_dashboard():
    mentions = database.get_mentions_by_influencer(current_user.id)
    total_scans = database.get_total_scans_for_influencer(current_user.id)
    pending = database.get_pending_campaigns_for_influencer(current_user.id)
    return render_template('influencer_dashboard.html', mentions=mentions,
                           total_scans=total_scans, pending_campaigns=pending)


@app.route('/influencer/settings', methods=['GET', 'POST'])
@login_required
@influencer_required
def influencer_settings():
    user_row = database.get_user_by_id(current_user.id)
    current_socials = json.loads(user_row['social_accounts'] or '[]')

    if request.method == 'POST':
        if not validate_csrf():
            return redirect(url_for('influencer_settings'))

        display_name = request.form.get('display_name', '').strip()
        handle = request.form.get('handle', '').strip() or None

        # Build social accounts from form fields
        platforms = request.form.getlist('social_platform')
        handles = request.form.getlist('social_handle')
        urls = request.form.getlist('social_url')
        socials = [
            {'platform': p.strip(), 'handle': h.strip(), 'url': u.strip()}
            for p, h, u in zip(platforms, handles, urls)
            if p.strip() and h.strip()
        ]

        if not display_name:
            flash('Display name cannot be empty.')
        else:
            database.update_user_settings(current_user.id, display_name, handle, socials)
            flash('Settings saved.')
            return redirect(url_for('influencer_settings'))

    user_row = database.get_user_by_id(current_user.id)
    current_socials = json.loads(user_row['social_accounts'] or '[]')
    return render_template('influencer_settings.html', user=user_row, socials=current_socials)


@app.route('/influencer/mention/new', methods=['GET', 'POST'])
@login_required
@influencer_required
def mention_new():
    businesses = []
    query = ''

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'search':
            query = request.form.get('query', '').strip()
            if query:
                businesses = database.search_businesses(query)

        elif action == 'add_new':
            if not validate_csrf():
                return redirect(url_for('mention_new'))
            name = request.form.get('name', '').strip()
            location = request.form.get('location', '').strip()
            discount_code = request.form.get('discount_code', '').strip()
            if not name or not location or not discount_code:
                flash('Please fill in all fields.')
            else:
                business_id = database.create_business(name, location)
                if database.mention_exists(current_user.id, business_id):
                    flash('You already have a mention for this business.')
                else:
                    database.create_mention(current_user.id, business_id, discount_code)
                    flash('Mention created. Share your referral link to start tracking.')
                    return redirect(url_for('influencer_dashboard'))

        elif action == 'select':
            if not validate_csrf():
                return redirect(url_for('mention_new'))
            business_id = request.form.get('business_id', type=int)
            discount_code = request.form.get('discount_code', '').strip()
            if not business_id or not discount_code:
                flash('Please select a business and enter a discount code.')
            elif database.mention_exists(current_user.id, business_id):
                flash('You already have a mention for this business.')
            else:
                database.create_mention(current_user.id, business_id, discount_code)
                flash('Mention created. Share your referral link to start tracking.')
                return redirect(url_for('influencer_dashboard'))

    return render_template('mention_new.html', businesses=businesses, query=query)


@app.route('/influencer/mention/<int:mention_id>')
@login_required
@influencer_required
def mention_detail(mention_id):
    mention = database.get_mention_by_id(mention_id)
    if not mention or mention['influencer_id'] != current_user.id:
        abort(403)
    scan_breakdown = database.get_scan_breakdown(mention_id)
    total_scans = sum(scan_breakdown.values())
    campaign = database.get_campaign_by_mention(mention_id)
    referral_url = f"{BASE_URL}/r/{mention['token']}"
    return render_template('mention_detail.html', mention=mention, scan_breakdown=scan_breakdown,
                           total_scans=total_scans, campaign=campaign, referral_url=referral_url)


@app.route('/influencer/mention/<int:mention_id>/qr')
@login_required
@influencer_required
def mention_qr_download(mention_id):
    mention = database.get_mention_by_id(mention_id)
    if not mention or mention['influencer_id'] != current_user.id:
        abort(403)
    referral_url = f"{BASE_URL}/r/{mention['token']}"
    buf = generate_qr_image(referral_url)
    return send_file(buf, mimetype='image/png', as_attachment=True,
                     download_name=f"scanref-{mention['token']}.png")


@app.route('/influencer/campaign/request/<int:mention_id>', methods=['POST'])
@login_required
@influencer_required
def campaign_request(mention_id):
    if not validate_csrf():
        return redirect(url_for('mention_detail', mention_id=mention_id))
    mention = database.get_mention_by_id(mention_id)
    if not mention or mention['influencer_id'] != current_user.id:
        abort(403)
    if mention['business_claimed_by'] is None:
        flash('This business has not registered on ScanRef yet.')
        return redirect(url_for('mention_detail', mention_id=mention_id))
    if database.get_campaign_by_mention(mention_id):
        flash('A partnership request already exists for this mention.')
        return redirect(url_for('mention_detail', mention_id=mention_id))
    commission_rate = request.form.get('commission_rate', type=float)
    notes = request.form.get('notes', '').strip() or None
    database.create_campaign(mention_id, current_user.id, commission_rate, notes)
    flash('Partnership request sent to the business.')
    return redirect(url_for('mention_detail', mention_id=mention_id))


@app.route('/influencer/campaign/<int:campaign_id>/respond', methods=['POST'])
@login_required
@influencer_required
def influencer_campaign_respond(campaign_id):
    if not validate_csrf():
        return redirect(url_for('influencer_dashboard'))
    campaign = database.get_campaign_by_id(campaign_id)
    if not campaign or campaign['influencer_id'] != current_user.id:
        abort(403)
    if campaign['initiated_by'] == current_user.id:
        flash('You cannot respond to your own request.')
        return redirect(url_for('influencer_dashboard'))
    action = request.form.get('action')
    if action == 'approve':
        database.update_campaign_status(campaign_id, 'active')
        flash('Partnership approved.')
    elif action == 'reject':
        database.update_campaign_status(campaign_id, 'rejected')
        flash('Partnership declined.')
    return redirect(url_for('influencer_dashboard'))


# ── Business routes ────────────────────────────────────────────────────────────

@app.route('/business/dashboard')
@login_required
@business_required
def business_dashboard():
    business = database.get_business_claimed_by(current_user.id)
    if not business:
        flash('Your business profile could not be found.')
        return redirect(url_for('home'))
    mentions = database.get_mentions_by_business(business['id'])
    # Parse socials for each influencer mention
    for m in mentions:
        m = dict(m)
    total_scans = database.get_total_scans_for_business(business['id'])
    pending = database.get_pending_campaigns_for_business(current_user.id)
    venue_url = f"{BASE_URL}/v/{business['venue_token']}"
    return render_template('business_dashboard.html', business=business, mentions=mentions,
                           total_scans=total_scans, pending_campaigns=pending, venue_url=venue_url)


@app.route('/business/settings', methods=['GET', 'POST'])
@login_required
@business_required
def business_settings():
    business = database.get_business_claimed_by(current_user.id)
    if not business:
        abort(404)

    if request.method == 'POST':
        if not validate_csrf():
            return redirect(url_for('business_settings'))

        name = request.form.get('name', '').strip()
        location = request.form.get('location', '').strip()
        address = request.form.get('address', '').strip() or None
        website = request.form.get('website', '').strip() or None

        platforms = request.form.getlist('social_platform')
        handles = request.form.getlist('social_handle')
        urls = request.form.getlist('social_url')
        socials = [
            {'platform': p.strip(), 'handle': h.strip(), 'url': u.strip()}
            for p, h, u in zip(platforms, handles, urls)
            if p.strip() and h.strip()
        ]

        if not name or not location:
            flash('Business name and location are required.')
        else:
            database.update_business_settings(business['id'], name, location, address, website, socials)
            flash('Business details saved.')
            return redirect(url_for('business_settings'))

    current_socials = json.loads(business['social_accounts'] or '[]')
    return render_template('business_settings.html', business=business, socials=current_socials)


@app.route('/business/qr')
@login_required
@business_required
def business_qr_download():
    business = database.get_business_claimed_by(current_user.id)
    if not business:
        abort(404)
    venue_url = f"{BASE_URL}/v/{business['venue_token']}"
    buf = generate_qr_image(venue_url)
    return send_file(buf, mimetype='image/png', as_attachment=True,
                     download_name=f"scanref-venue-{business['venue_token']}.png")


@app.route('/business/campaign/<int:campaign_id>/respond', methods=['POST'])
@login_required
@business_required
def business_campaign_respond(campaign_id):
    if not validate_csrf():
        return redirect(url_for('business_dashboard'))
    campaign = database.get_campaign_by_id(campaign_id)
    if not campaign:
        abort(404)
    business = database.get_business_claimed_by(current_user.id)
    if not business or campaign['business_claimed_by'] != current_user.id:
        abort(403)
    if campaign['initiated_by'] == current_user.id:
        flash('You cannot respond to your own request.')
        return redirect(url_for('business_dashboard'))
    action = request.form.get('action')
    if action == 'approve':
        database.update_campaign_status(campaign_id, 'active')
        flash('Partnership approved.')
    elif action == 'reject':
        database.update_campaign_status(campaign_id, 'rejected')
        flash('Partnership declined.')
    return redirect(url_for('business_dashboard'))


@app.route('/business/claim', methods=['GET', 'POST'])
@login_required
@business_required
def business_claim():
    businesses = []
    query = ''

    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'search':
            query = request.form.get('query', '').strip()
            if query:
                businesses = database.search_businesses(query)
                businesses = [b for b in businesses if b['claimed_by'] is None]
        elif action == 'claim':
            if not validate_csrf():
                return redirect(url_for('business_claim'))
            business_id = request.form.get('business_id', type=int)
            if business_id:
                database.create_claim_request(business_id, current_user.id)
                flash('Claim request submitted. Our team will review and approve it shortly.')
                return redirect(url_for('business_dashboard'))

    return render_template('business_claim.html', businesses=businesses, query=query)


# ── Customer routes ────────────────────────────────────────────────────────────

@app.route('/customer/dashboard')
@login_required
@customer_required
def customer_dashboard():
    visits = database.get_scans_for_customer(current_user.id)
    return render_template('customer_dashboard.html', visits=visits)


# ── Admin routes ───────────────────────────────────────────────────────────────

@app.route('/admin/dashboard')
@login_required
@admin_required
def admin_dashboard():
    user_counts = database.get_platform_user_counts()
    total_scans = database.get_platform_scan_total()
    pending_claims = database.get_pending_claim_requests()
    unclaimed_biz = database.get_unclaimed_businesses_with_scans()
    unknown_reports = database.get_unknown_influencer_reports()
    return render_template('admin_dashboard.html', user_counts=user_counts,
                           total_scans=total_scans, pending_claims=pending_claims,
                           unclaimed_biz=unclaimed_biz, unknown_reports=unknown_reports)


@app.route('/admin/users')
@login_required
@admin_required
def admin_users():
    query = request.args.get('q', '').strip()
    users = database.get_all_users(query or None)
    return render_template('admin_users.html', users=users, query=query)


@app.route('/admin/users/<int:user_id>/delete', methods=['POST'])
@login_required
@admin_required
def admin_delete_user(user_id):
    if not validate_csrf():
        return redirect(url_for('admin_users'))
    if user_id == current_user.id:
        flash('You cannot delete your own admin account.')
        return redirect(url_for('admin_users'))
    database.gdpr_delete_user(user_id)
    flash('User account has been anonymised and deleted.')
    return redirect(url_for('admin_users'))


@app.route('/admin/claims')
@login_required
@admin_required
def admin_claims():
    claims = database.get_pending_claim_requests()
    return render_template('admin_claims.html', claims=claims)


@app.route('/admin/claims/<int:claim_id>/respond', methods=['POST'])
@login_required
@admin_required
def admin_claim_respond(claim_id):
    if not validate_csrf():
        return redirect(url_for('admin_claims'))
    action = request.form.get('action')
    notes = request.form.get('admin_notes', '').strip() or None
    status = 'approved' if action == 'approve' else 'rejected'
    database.respond_to_claim_request(claim_id, status, notes)
    flash(f'Claim request {status}.')
    return redirect(url_for('admin_claims'))


@app.route('/admin/unknown-influencers')
@login_required
@admin_required
def admin_unknown_influencers():
    reports = database.get_unknown_influencer_reports()
    return render_template('admin_unknown_influencers.html', reports=reports)


@app.route('/admin/blog')
@login_required
@admin_required
def admin_blog():
    posts = database.get_all_blog_posts()
    return render_template('admin_blog.html', posts=posts)


@app.route('/admin/blog/new', methods=['GET', 'POST'])
@login_required
@admin_required
def admin_blog_new():
    if request.method == 'POST':
        if not validate_csrf():
            return redirect(url_for('admin_blog_new'))
        title = request.form.get('title', '').strip()
        body = request.form.get('body', '').strip()
        published = 1 if request.form.get('published') else 0
        if not title or not body:
            flash('Title and body are required.')
        else:
            database.create_blog_post(title, body, current_user.id, published)
            flash('Blog post created.')
            return redirect(url_for('admin_blog'))
    return render_template('admin_blog_edit.html', post=None)


@app.route('/admin/blog/<int:post_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def admin_blog_edit(post_id):
    post = database.get_blog_post_by_id(post_id)
    if not post:
        abort(404)
    if request.method == 'POST':
        if not validate_csrf():
            return redirect(url_for('admin_blog_edit', post_id=post_id))
        title = request.form.get('title', '').strip()
        body = request.form.get('body', '').strip()
        published = 1 if request.form.get('published') else 0
        if not title or not body:
            flash('Title and body are required.')
        else:
            database.update_blog_post(post_id, title, body, published)
            flash('Post updated.')
            return redirect(url_for('admin_blog'))
    return render_template('admin_blog_edit.html', post=post)


@app.route('/admin/blog/<int:post_id>/delete', methods=['POST'])
@login_required
@admin_required
def admin_blog_delete(post_id):
    if not validate_csrf():
        return redirect(url_for('admin_blog'))
    database.delete_blog_post(post_id)
    flash('Post deleted.')
    return redirect(url_for('admin_blog'))


@app.route('/admin/newsletter')
@login_required
@admin_required
def admin_newsletter():
    drafts = database.get_all_newsletter_drafts()
    return render_template('admin_newsletter.html', drafts=drafts)


@app.route('/admin/newsletter/new', methods=['GET', 'POST'])
@login_required
@admin_required
def admin_newsletter_new():
    if request.method == 'POST':
        if not validate_csrf():
            return redirect(url_for('admin_newsletter_new'))
        subject = request.form.get('subject', '').strip()
        body = request.form.get('body', '').strip()
        audience = request.form.get('audience', 'all').strip()
        if not subject or not body:
            flash('Subject and body are required.')
        else:
            database.create_newsletter_draft(subject, body, audience, current_user.id)
            flash('Newsletter draft saved.')
            return redirect(url_for('admin_newsletter'))
    return render_template('admin_newsletter_new.html')


@app.route('/admin/newsletter/<int:draft_id>/delete', methods=['POST'])
@login_required
@admin_required
def admin_newsletter_delete(draft_id):
    if not validate_csrf():
        return redirect(url_for('admin_newsletter'))
    database.delete_newsletter_draft(draft_id)
    flash('Draft deleted.')
    return redirect(url_for('admin_newsletter'))


@app.route('/admin/gdpr/sar/<int:user_id>')
@login_required
@admin_required
def admin_gdpr_sar(user_id):
    data = database.gdpr_export_user(user_id)
    if not data:
        abort(404)
    return jsonify(data)


@app.route('/admin/gdpr/delete/<int:user_id>', methods=['GET', 'POST'])
@login_required
@admin_required
def admin_gdpr_delete(user_id):
    user = database.get_user_by_id(user_id)
    if not user:
        abort(404)
    if request.method == 'POST':
        if not validate_csrf():
            return redirect(url_for('admin_gdpr_delete', user_id=user_id))
        if user_id == current_user.id:
            flash('You cannot delete your own admin account.')
            return redirect(url_for('admin_users'))
        database.gdpr_delete_user(user_id)
        flash(f'User data has been anonymised (Right to be Forgotten fulfilled).')
        return redirect(url_for('admin_users'))
    return render_template('admin_gdpr_confirm.html', user=user)


# ── Error handlers ─────────────────────────────────────────────────────────────

@app.errorhandler(403)
def forbidden(e):
    return render_template('error.html', code=403, message='You do not have permission to view this page.'), 403


@app.errorhandler(404)
def not_found(e):
    return render_template('error.html', code=404, message='The page you are looking for does not exist.'), 404


# ── Run ────────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    app.run(debug=True)
