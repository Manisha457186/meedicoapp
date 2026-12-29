import io
import datetime
import functools
import random
import smtplib
from email.mime.text import MIMEText
import jwt
from flask import Flask, render_template, request, jsonify, redirect, url_for, session, flash, send_file
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

from models import init_db, execute_query

app = Flask(__name__)
app.secret_key = "meedico_super_secret_key"
CORS(app)

# Google Mail SMTP Configuration
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
SENDER_EMAIL = "your_google_email@gmail.com"
SENDER_PASSWORD = "your_app_password"

with app.app_context():
    init_db()

def send_google_mail_otp(to_email, otp_code):
    body = f"Hello,\n\nYour Meedicoapp password reset OTP code is: {otp_code}\nThis code is valid for 10 minutes.\n\nIf you did not request this, please ignore this email."
    try:
        msg = MIMEText(body)
        msg['Subject'] = "Meedicoapp Password Reset OTP"
        msg['From'] = SENDER_EMAIL
        msg['To'] = to_email
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(SENDER_EMAIL, SENDER_PASSWORD)
            server.send_message(msg)
    except Exception as e:
        print(f"\n--- [FALLBACK CONSOLE MAIL DISPATCH] ---")
        print(f"To: {to_email}\nOTP: {otp_code}\nError Log: {e}")
        print(f"---------------------------------------\n")

def login_required(f):
    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash("Please log in to access this feature.", "warning")
            return redirect(url_for('login_page'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('role') != 'admin':
            flash("Administrator rights required.", "danger")
            return redirect(url_for('user_dashboard'))
        return f(*args, **kwargs)
    return decorated_function

# --- Authentication & General Pages ---

@app.route('/')
def index():
    if 'user_id' in session:
        if session.get('role') == 'admin':
            return redirect(url_for('admin_dashboard'))
        return redirect(url_for('user_dashboard'))
    return redirect(url_for('login_page'))

@app.route('/login', methods=['GET', 'POST'])
def login_page():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = execute_query("SELECT * FROM users WHERE email = ?", (email,), fetch_one=True)
        
        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['name'] = user['name']
            session['email'] = user['email']
            session['role'] = user['role']
            
            # Generate JWT Token expiring in 5 minutes
            token = jwt.encode({
                'user_id': user['id'],
                'role': user['role'],
                'exp': datetime.datetime.utcnow() + datetime.timedelta(minutes=5)
            }, app.secret_key, algorithm="HS256")
            session['jwt_token'] = token
            
            flash("Login successful!", "success")
            if user['role'] == 'admin':
                return redirect(url_for('admin_dashboard'))
            return redirect(url_for('user_dashboard'))
        else:
            flash("Invalid email or password.", "danger")
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register_page():
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        password = generate_password_hash(request.form.get('password'))
        
        try:
            execute_query("INSERT INTO users (name, email, password) VALUES (?, ?, ?)", 
                          (name, email, password), commit=True)
            flash("Registration complete! Please sign in.", "success")
            return redirect(url_for('login_page'))
        except Exception:
            flash("This email address is already registered.", "danger")
    return render_template('register.html')

@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'send_otp':
            email = request.form.get('email')
            user = execute_query("SELECT * FROM users WHERE email = ?", (email,), fetch_one=True)
            if user:
                otp = str(random.randint(100000, 999999))
                expires = datetime.datetime.now() + datetime.timedelta(minutes=10)
                
                execute_query("INSERT OR REPLACE INTO otps (email, otp, expires_at) VALUES (?, ?, ?)",
                              (email, otp, expires), commit=True)
                
                send_google_mail_otp(email, otp)
                flash("An OTP has been sent to your email.", "info")
                return render_template('forgot_password.html', email=email, otp_sent=True)
            else:
                flash("No registered user found with that email address.", "danger")
                
        elif action == 'verify_reset':
            email = request.form.get('email')
            user_otp = request.form.get('otp')
            new_password = generate_password_hash(request.form.get('new_password'))
            
            record = execute_query("SELECT * FROM otps WHERE email = ?", (email,), fetch_one=True)
            if record and record['otp'] == user_otp:
                execute_query("UPDATE users SET password = ? WHERE email = ?", (new_password, email), commit=True)
                execute_query("DELETE FROM otps WHERE email = ?", (email,), commit=True)
                flash("Password updated successfully. Please log in.", "success")
                return redirect(url_for('login_page'))
            else:
                flash("Invalid OTP entered.", "danger")
                return render_template('forgot_password.html', email=email, otp_sent=True)

    return render_template('forgot_password.html', otp_sent=False)

@app.route('/logout')
def logout():
    session.clear()
    flash("Logged out successfully.", "info")
    return redirect(url_for('login_page'))

@app.route('/collaborations')
def collaborations():
    return render_template('collaborations.html')

# --- Patient Dashboard Routes ---

@app.route('/dashboard/user')
@login_required
def user_dashboard():
    user_id = session['user_id']
    user = execute_query("SELECT * FROM users WHERE id = ?", (user_id,), fetch_one=True)
    bookings = execute_query("SELECT * FROM bookings WHERE patient_id = ?", (user_id,), fetch_all=True)
    metrics = execute_query("SELECT * FROM health_metrics WHERE patient_id = ? ORDER BY recorded_at DESC", (user_id,), fetch_all=True)
    
    return render_template('dashboard_user.html', user=user, bookings=bookings, metrics=metrics)

@app.route('/user/profile/update', methods=['POST'])
@login_required
def update_profile():
    user_id = session['user_id']
    name = request.form.get('name')
    execute_query("UPDATE users SET name = ? WHERE id = ?", (name, user_id), commit=True)
    session['name'] = name
    flash("Profile name updated successfully.", "success")
    return redirect(url_for('user_dashboard'))

@app.route('/user/book-op', methods=['POST'])
@login_required
def user_book_op():
    user_id = session['user_id']
    doctor = request.form.get('doctor_name')
    dept = request.form.get('department')
    date = request.form.get('booking_date')
    slot = request.form.get('time_slot')
    
    execute_query("INSERT INTO bookings (patient_id, doctor_name, department, booking_date, time_slot) VALUES (?, ?, ?, ?, ?)",
                  (user_id, doctor, dept, date, slot), commit=True)
    
    flash("OP Appointment requested successfully!", "success")
    return redirect(url_for('user_dashboard'))

@app.route('/user/op/edit', methods=['POST'])
@login_required
def user_edit_op():
    booking_id = request.form.get('booking_id')
    date = request.form.get('booking_date')
    slot = request.form.get('time_slot')
    
    execute_query("UPDATE bookings SET booking_date = ?, time_slot = ? WHERE id = ? AND patient_id = ?",
                  (date, slot, booking_id, session['user_id']), commit=True)
    flash("Appointment slot updated.", "success")
    return redirect(url_for('user_dashboard'))

@app.route('/user/op/delete/<int:booking_id>', methods=['POST'])
@login_required
def user_delete_op(booking_id):
    execute_query("DELETE FROM bookings WHERE id = ? AND patient_id = ?", (booking_id, session['user_id']), commit=True)
    flash("OP Appointment cancelled.", "info")
    return redirect(url_for('user_dashboard'))

@app.route('/user/report/download/<int:booking_id>')
@login_required
def download_pdf_report(booking_id):
    booking = execute_query("SELECT * FROM bookings WHERE id = ? AND patient_id = ?", 
                            (booking_id, session['user_id']), fetch_one=True)
    user = execute_query("SELECT * FROM users WHERE id = ?", (session['user_id'],), fetch_one=True)
    latest_metric = execute_query("SELECT * FROM health_metrics WHERE patient_id = ? ORDER BY recorded_at DESC LIMIT 1", 
                                  (session['user_id'],), fetch_one=True)

    if not booking or not booking['test_reports']:
        flash("Report not found or not available yet.", "danger")
        return redirect(url_for('user_dashboard'))

    # Build PDF stream using ReportLab
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    story = []
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle('HeaderTitle', parent=styles['Heading1'], fontName='Helvetica-Bold', fontSize=18, textColor=colors.HexColor("#0D6EFD"))
    norm_text = ParagraphStyle('NormText', fontName='Helvetica', fontSize=10, textColor=colors.HexColor("#212529"))
    bold_label = ParagraphStyle('BoldLabel', fontName='Helvetica-Bold', fontSize=10, textColor=colors.HexColor("#212529"))

    story.append(Paragraph("<b>Meedicoapp Outpatient & Health Center</b>", title_style))
    story.append(Paragraph("Official Diagnostic Test & Consultation Report", styles['Normal']))
    story.append(Spacer(1, 10))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#0D6EFD"), spaceAfter=15))

    patient_info_data = [
        [Paragraph("<b>Patient Name:</b>", bold_label), Paragraph(user['name'], norm_text), Paragraph("<b>Booking ID:</b>", bold_label), Paragraph(f"#{booking['id']}", norm_text)],
        [Paragraph("<b>Doctor:</b>", bold_label), Paragraph(booking['doctor_name'], norm_text), Paragraph("<b>Department:</b>", bold_label), Paragraph(booking['department'], norm_text)],
        [Paragraph("<b>Date & Slot:</b>", bold_label), Paragraph(f"{booking['booking_date']} ({booking['time_slot']})", norm_text), Paragraph("<b>Status:</b>", bold_label), Paragraph(booking['status'], norm_text)]
    ]
    info_table = Table(patient_info_data, colWidths=[1.2*inch, 2.3*inch, 1.2*inch, 2.3*inch])
    info_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#F8F9FA")),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#DEE2E6")),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
    ]))
    story.append(info_table)
    story.append(Spacer(1, 15))

    story.append(Paragraph("<b>Recorded Health Vitals</b>", styles['Heading3']))
    if latest_metric:
        metrics_data = [
            [Paragraph("<b>Height</b>", bold_label), Paragraph("<b>Weight</b>", bold_label), Paragraph("<b>Blood Pressure</b>", bold_label), Paragraph("<b>Sugar</b>", bold_label), Paragraph("<b>Thyroid</b>", bold_label), Paragraph("<b>Sight</b>", bold_label)],
            [Paragraph(f"{latest_metric['height']} cm", norm_text), Paragraph(f"{latest_metric['weight']} kg", norm_text), Paragraph(str(latest_metric['bp']), norm_text), Paragraph(f"{latest_metric['sugar']} mg/dL", norm_text), Paragraph(str(latest_metric['thyroid']), norm_text), Paragraph(str(latest_metric['sight']), norm_text)]
        ]
        m_table = Table(metrics_data, colWidths=[1.16*inch]*6)
        m_table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor("#E9ECEF")),
            ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#DEE2E6")),
            ('TOPPADDING', (0,0), (-1,-1), 6),
            ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ]))
        story.append(m_table)
    else:
        story.append(Paragraph("No vitals recorded at time of test.", norm_text))

    story.append(Spacer(1, 15))
    story.append(Paragraph("<b>Test Report Summary & Notes</b>", styles['Heading3']))
    notes_table = Table([[Paragraph(booking['test_reports'], norm_text)]], colWidths=[7*inch])
    notes_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#FFF3CD")),
        ('BOX', (0,0), (-1,-1), 1, colors.HexColor("#FFECB5")),
        ('PADDING', (0,0), (-1,-1), 10),
    ]))
    story.append(notes_table)

    doc.build(story)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name=f"Meedico_Report_#{booking['id']}.pdf", mimetype='application/pdf')

# --- Admin Dashboard Routes ---

@app.route('/dashboard/admin')
@login_required
@admin_required
def admin_dashboard():
    users = execute_query("SELECT id, name, email, role, created_at FROM users", fetch_all=True)
    bookings = execute_query("""
        SELECT bookings.*, users.name as patient_name, users.email 
        FROM bookings JOIN users ON bookings.patient_id = users.id
    """, fetch_all=True)
    staff = execute_query("SELECT * FROM staff", fetch_all=True)
    
    stats = {
        'total_users': len(users),
        'active_bookings': len([b for b in bookings if b['status'] != 'Cancelled']),
        'pending_approvals': len([b for b in bookings if b['status'] == 'Pending']),
        'total_staff': len(staff)
    }
    
    return render_template('dashboard_admin.html', users=users, bookings=bookings, staff=staff, stats=stats)

@app.route('/admin/user/update', methods=['POST'])
@login_required
@admin_required
def admin_update_user():
    user_id = request.form.get('user_id')
    name = request.form.get('name')
    role = request.form.get('role')
    execute_query("UPDATE users SET name = ?, role = ? WHERE id = ?", (name, role, user_id), commit=True)
    flash("User account details updated.", "success")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/user/delete/<int:user_id>', methods=['POST'])
@login_required
@admin_required
def admin_delete_user(user_id):
    execute_query("DELETE FROM users WHERE id = ?", (user_id,), commit=True)
    flash("User account deleted.", "warning")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/op/status', methods=['POST'])
@login_required
@admin_required
def admin_op_status():
    booking_id = request.form.get('booking_id')
    status = request.form.get('status')
    execute_query("UPDATE bookings SET status = ? WHERE id = ?", (status, booking_id), commit=True)
    flash(f"Booking #{booking_id} status updated to {status}.", "success")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/op/report', methods=['POST'])
@login_required
@admin_required
def admin_upload_report():
    booking_id = request.form.get('booking_id')
    report_notes = request.form.get('test_reports')
    execute_query("UPDATE bookings SET test_reports = ? WHERE id = ?", (report_notes, booking_id), commit=True)
    flash(f"Test report updated for Booking #{booking_id}.", "success")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/health-metrics/add', methods=['POST'])
@login_required
@admin_required
def admin_add_health_metrics():
    patient_id = request.form.get('patient_id')
    height = request.form.get('height')
    weight = request.form.get('weight')
    bp = request.form.get('bp')
    sugar = request.form.get('sugar')
    thyroid = request.form.get('thyroid')
    sight = request.form.get('sight')
    
    execute_query("""
        INSERT INTO health_metrics (patient_id, height, weight, bp, sugar, thyroid, sight)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (patient_id, height, weight, bp, sugar, thyroid, sight), commit=True)
    
    flash("Health vitals recorded.", "success")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/staff/add', methods=['POST'])
@login_required
@admin_required
def admin_add_staff():
    name = request.form.get('name')
    role = request.form.get('role')
    dept = request.form.get('department')
    shift = request.form.get('shift')
    
    execute_query("INSERT INTO staff (name, role, department, shift) VALUES (?, ?, ?, ?)",
                  (name, role, dept, shift), commit=True)
    flash("Staff member added.", "success")
    return redirect(url_for('admin_dashboard'))

if __name__ == '__main__':
    app.run(debug=True, port=5000)