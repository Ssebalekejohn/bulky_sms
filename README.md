# BulkSMS Platform

A Django-based bulk SMS platform with user accounts, credit billing, campaign management, CSV contact uploads, scheduled SMS, and a developer REST API.

## Features

- User registration & login
- Buy SMS credits (package-based billing)
- Quick Send SMS to multiple numbers
- Campaign management with contact groups
- Upload contacts via CSV
- Schedule SMS for future delivery
- Full REST API with API key authentication
- Admin dashboard

## Setup

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure environment
Edit `.env` or set environment variables:
```
SECRET_KEY=your-secret-key
DEBUG=True
SMS_PROVIDER=mock          # mock | africastalking | twilio
AT_USERNAME=sandbox
AT_API_KEY=your-key
REDIS_URL=redis://localhost:6379/0
```

### 3. Run migrations
```bash
python manage.py migrate
python manage.py seed_packages     # creates credit packages
python manage.py setup_tasks       # registers celery beat tasks
python manage.py createsuperuser
```

### 4. Start the server
```bash
python manage.py runserver
```

### 5. Start Celery (for async SMS sending & scheduling)
```bash
# Worker
celery -A sms_platform worker --loglevel=info

# Beat scheduler (for scheduled SMS)
celery -A sms_platform beat --loglevel=info
```

## Default Admin
- URL: http://127.0.0.1:8000/admin/
- Username: `admin` / Password: `admin123` *(change in production)*

---

## REST API

Base URL: `http://your-domain/api/v1/`

All API requests require the header:
```
X-API-Key: your-api-key
```

Get your API key from **Profile & API** page in the dashboard.

---

### Send SMS
```
POST /api/v1/sms/send/
```
**Body:**
```json
{
  "to": ["+254712345678", "+254798765432"],
  "message": "Hello from BulkSMS!",
  "sender_id": "MyBrand",
  "scheduled_at": null
}
```
**Response:**
```json
{
  "campaign_id": 1,
  "status": "sending",
  "recipients": 2,
  "estimated_credits": 2
}
```

---

### List Campaigns
```
GET /api/v1/sms/campaigns/
```

### Get Campaign Detail
```
GET /api/v1/sms/campaigns/{id}/
```

### SMS Logs
```
GET /api/v1/sms/logs/
```

---

### Contacts
```
GET    /api/v1/contacts/          # list contacts
POST   /api/v1/contacts/          # create contact
GET    /api/v1/contacts/{id}/     # get contact
PUT    /api/v1/contacts/{id}/     # update contact
DELETE /api/v1/contacts/{id}/     # delete contact
```
**Create contact body:**
```json
{
  "phone": "+254712345678",
  "name": "John Doe",
  "group": "Customers"
}
```

---

### Billing
```
GET /api/v1/billing/balance/        # get credit balance
GET /api/v1/billing/transactions/   # transaction history
```

---

## SMS Providers

### Africa's Talking (recommended for Africa)
```
SMS_PROVIDER=africastalking
AT_USERNAME=your-username
AT_API_KEY=your-api-key
```

### Twilio
```
SMS_PROVIDER=twilio
TWILIO_ACCOUNT_SID=your-sid
TWILIO_AUTH_TOKEN=your-token
TWILIO_FROM_NUMBER=+1234567890
```

### Mock (development)
```
SMS_PROVIDER=mock
```
Prints SMS to console, no real sending.

---

## CSV Contact Format

```csv
phone,name,group
+254712345678,John Doe,Customers
+254798765432,Jane Smith,VIP
+1234567890,,
```

- `phone` — required, include country code
- `name` — optional
- `group` — optional, used for campaign targeting

---

## Production Checklist

- [ ] Set `DEBUG=False`
- [ ] Set a strong `SECRET_KEY`
- [ ] Configure PostgreSQL database
- [ ] Set up Redis for Celery
- [ ] Integrate a real payment gateway (Stripe, M-Pesa, PayPal)
- [ ] Configure a real SMS provider (Africa's Talking or Twilio)
- [ ] Run `collectstatic`
- [ ] Set up a process manager (Supervisor/systemd) for Celery worker & beat
