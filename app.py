import os
import socket
import urllib.request
from datetime import datetime

from flask import Flask, render_template, jsonify, request, redirect, url_for

app = Flask(__name__)

# ---------------------------------------------------------------------------
# Feature flags — flip these on once Member 4's DynamoDB table / S3 bucket
# are ready. Until then the app runs entirely on the mock data below, so
# you can deploy on EC2 + ALB + ASG and demo independently of the rest of
# the team's pieces.
#
# Set as environment variables on the EC2 instance (or in the Launch
# Template's user-data), e.g.:
#   export USE_DYNAMODB=true
#   export USE_S3=true
# ---------------------------------------------------------------------------
USE_DYNAMODB = os.environ.get("USE_DYNAMODB", "false").lower() == "true"
USE_S3 = os.environ.get("USE_S3", "false").lower() == "true"

DYNAMODB_TABLE = os.environ.get("DYNAMODB_TABLE", "UniSpotEvents")
S3_BUCKET = os.environ.get("S3_BUCKET", "unispot-event-images")
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")


# ---------------------------------------------------------------------------
# Instance identity — this is what proves the Load Balancer is distributing
# requests across multiple EC2 instances. Uses IMDSv2 (token-based, the
# secure option) when running on EC2; falls back to the local hostname for
# local development off AWS.
# ---------------------------------------------------------------------------
def get_instance_id():
    try:
        token_req = urllib.request.Request(
            "http://169.254.169.254/latest/api/token",
            method="PUT",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "21600"},
        )
        token = urllib.request.urlopen(token_req, timeout=1).read().decode()

        id_req = urllib.request.Request(
            "http://169.254.169.254/latest/meta-data/instance-id",
            headers={"X-aws-ec2-metadata-token": token},
        )
        return urllib.request.urlopen(id_req, timeout=1).read().decode()
    except Exception:
        return f"local-{socket.gethostname()}"


INSTANCE_ID = get_instance_id()


# ---------------------------------------------------------------------------
# Event data. get_events() currently returns mock data. Once Member 4's
# DynamoDB table exists, set USE_DYNAMODB=true and fill in the query in
# get_events_from_dynamodb() below — keep the same list-of-dicts shape so
# the template doesn't need to change.
# ---------------------------------------------------------------------------
MOCK_EVENTS = [
    {
        "event_id": "1",
        "name": "Freshers Welcome Fair",
        "category": "Social",
        "date": "2026-09-05",
        "location": "Main Campus Quad",
        "spaces": 120,
        "image": "event1.jpg",
    },
    {
        "event_id": "2",
        "name": "Hackathon: Build for Good",
        "category": "Workshop",
        "date": "2026-09-12",
        "location": "Engineering Building, Lab 3",
        "spaces": 40,
        "image": "event2.jpg",
    },
    {
        "event_id": "3",
        "name": "Football Tournament — Faculty Cup",
        "category": "Sports",
        "date": "2026-09-20",
        "location": "Sports Complex Field A",
        "spaces": 200,
        "image": "event3.jpg",
    },
    {
        "event_id": "4",
        "name": "Robotics Club Open Day",
        "category": "Club Activity",
        "date": "2026-09-25",
        "location": "Robotics Lab",
        "spaces": 30,
        "image": "event4.jpg",
    },
    {
        "event_id": "5",
        "name": "Career Fair: Tech Employers",
        "category": "Workshop",
        "date": "2026-10-02",
        "location": "Auditorium",
        "spaces": 300,
        "image": "event5.jpg",
    },
]


def get_events():
    if USE_DYNAMODB:
        return get_events_from_dynamodb()
    return MOCK_EVENTS


def get_events_from_dynamodb():
    import boto3

    dynamodb = boto3.resource("dynamodb", region_name=AWS_REGION)
    table = dynamodb.Table(DYNAMODB_TABLE)
    response = table.scan()

    events = []
    for item in response.get("Items", []):
        events.append({
            "event_id": item.get("EventID"),
            "name": item.get("EventName"),
            "category": item.get("Category"),
            "date": item.get("Date"),
            "location": item.get("Location"),
            "spaces": int(item.get("AvailableSpaces", 0)),
            "total_spaces": int(item.get("TotalSpaces", 0)),
            "image": item.get("ImageKey"),
        })
    return events


def get_image_url(image_key):
    """
    Returns a local placeholder path until USE_S3=true, at which point it
    points at the S3 bucket instead. Coordinate the access method (public
    read vs. presigned URLs) with Member 4.
    """
    if USE_S3:
        return f"https://{S3_BUCKET}.s3.amazonaws.com/{image_key}"
    return f"/static/images/{image_key}"


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route("/")
def home():
    events = get_events()
    for event in events:
        event["image_url"] = get_image_url(event.get("image", ""))
    return render_template(
        "index.html",
        events=events,
        instance_id=INSTANCE_ID,
        year=datetime.utcnow().year,
    )


# ---------------------------------------------------------------------------
# Register Interest route
# ---------------------------------------------------------------------------
# IAM NOTE (for Member 5): When USE_DYNAMODB=true this route calls
# dynamodb:UpdateItem with a ConditionExpression.  Add the
# "dynamodb:UpdateItem" action to the EC2 instance profile's IAM policy
# only once this feature is confirmed as in-scope for the deployment.
# ---------------------------------------------------------------------------
@app.route("/register/<event_id>", methods=["POST"])
def register(event_id):
    """Decrement available spaces by 1 (floor 0) for the given event.

    Returns JSON when the request carries ``Accept: application/json``
    (i.e. the fetch() path), otherwise redirects back to the home page
    so the feature degrades gracefully without JavaScript.
    """
    wants_json = request.accept_mimetypes.best == "application/json"

    if USE_DYNAMODB:
        success, remaining = _register_dynamodb(event_id)
    else:
        success, remaining = _register_mock(event_id)

    if wants_json:
        if success:
            return jsonify(status="ok", spaces=remaining), 200
        return jsonify(status="full", spaces=0), 409

    # JS-disabled fallback: plain form POST → redirect back to home
    return redirect(url_for("home"))


def _register_mock(event_id):
    """Decrement spaces in the in-process MOCK_EVENTS list.

    Thread-safety note: the GIL gives us enough protection for a single
    Gunicorn *sync* worker; with multiple workers each process has its own
    memory so counts diverge — that's acceptable for offline demo use.
    """
    for event in MOCK_EVENTS:
        if str(event["event_id"]) == str(event_id):
            if event["spaces"] > 0:
                event["spaces"] -= 1
                return True, event["spaces"]
            return False, 0
    return False, 0


def _register_dynamodb(event_id):
    """Atomically decrement spaces in DynamoDB using a conditional update.

    Uses a ConditionExpression (spaces > 0) so that two concurrent EC2
    instances can never both decrement the same last space — one will
    receive a ConditionalCheckFailedException and we return 'full'.
    No read-then-write; the entire check+decrement is one atomic operation.
    """
    import boto3
    from botocore.exceptions import ClientError

    dynamodb = boto3.resource("dynamodb", region_name=AWS_REGION)
    table = dynamodb.Table(DYNAMODB_TABLE)
    try:
        resp = table.update_item(
            Key={"event_id": event_id},
            UpdateExpression="SET spaces = spaces - :one",
            ConditionExpression="spaces > :zero",
            ExpressionAttributeValues={":one": 1, ":zero": 0},
            ReturnValues="UPDATED_NEW",
        )
        remaining = int(resp["Attributes"].get("spaces", 0))
        return True, remaining
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False, 0
        raise


@app.route("/health")
def health():
    # The ALB target group health check hits this. Keep it independent of
    # DynamoDB/S3 so a data-layer hiccup doesn't get a healthy instance
    # killed and replaced by the Auto Scaling Group.
    return jsonify(status="ok", instance_id=INSTANCE_ID), 200


if __name__ == "__main__":
    port = int(os.environ.get("APP_PORT", "80"))
    app.run(host="0.0.0.0", port=port, debug=False)
