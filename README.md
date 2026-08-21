# UniSpot — Member 1: EC2 Application

Flask web app for the UniSpot campus events platform. Covers the "Minimum
Application Features" from the project brief:

- Homepage with UniSpot branding + nav menu
- Event list (name, date, category, location) — 5 mock events included,
  ready to swap for DynamoDB
- Event images — placeholder images, ready to swap for S3
- Displays the responding EC2 instance ID (proves ALB load balancing)
- `/health` endpoint for the ALB target group health check
- "No events available" fallback state

Runs entirely standalone right now (mock data), so you can deploy on EC2 +
ALB + ASG and demo before DynamoDB/S3 exist.

## Run locally

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
```

Visit `http://localhost:80` (may need `sudo` for port 80 locally — or set
`APP_PORT=8080` to avoid that).

## Deploy on EC2

1. Copy this folder to the instance (e.g. `/opt/unispot`), or have it
   pulled from git in the Launch Template's user-data script.
2. Install dependencies:
   ```bash
   cd /opt/unispot
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```
3. Use `unispot.service` (included) to run it as a systemd service so it
   survives reboots and auto-starts — this matters for the Auto Scaling
   Group, since new instances need to come up working with zero manual
   steps.
4. Point the ALB target group's health check at `/health` on port 80 (or
   whatever port you configure).

No AWS access keys go in the code or environment — once Member 5 attaches
an IAM instance role, `boto3` picks up credentials automatically.

## Turning on DynamoDB / S3

Once Member 4's resources exist, set these env vars (see `unispot.service`):

```
USE_DYNAMODB=true
USE_S3=true
DYNAMODB_TABLE=<actual table name>
S3_BUCKET=<actual bucket name>
AWS_REGION=<actual region>
```

Then fill in the real query in `get_events_from_dynamodb()` in `app.py` if
the table schema differs from the mock event shape — coordinate attribute
names with Member 4 first so this is a one-line change.

## Things to coordinate with teammates

- **Member 3 (ASG / Launch Template):** confirm how the app should start
  on boot (systemd unit provided, or a different approach) and which port
  it listens on.
- **Member 2 (ALB):** health check path is `/health`, returns `200` with
  JSON `{"status": "ok", "instance_id": "..."}`.
- **Member 4 (DynamoDB/S3):** table name, item attribute names, bucket
  name, and how images are referenced (public URL vs. presigned).
- **Member 5 (IAM):** the app needs an instance role with read access to
  the DynamoDB table and the S3 bucket (write access to DynamoDB only if
  you implement the registration bonus feature).

## Structure

```
unispot/
├── app.py              # Flask app — routes, mock data, AWS integration stubs
├── requirements.txt
├── unispot.service      # systemd unit example for EC2 deployment
├── templates/
│   └── index.html       # homepage template
└── static/
    ├── style.css
    └── images/           # put local placeholder images here for dev
```
