"""Sending e-mails through the SMTP server given in .env."""
import os
import smtplib
import ssl
from email.message import EmailMessage


def configured():
    """SITE_URL is needed too: links in e-mails must never come from the request."""
    return all(os.environ.get(name) for name in ('SMTP_HOST', 'MAIL_FROM', 'SITE_URL'))


def site_link(path):
    return os.environ['SITE_URL'].rstrip('/') + path


def send(to, subject, text):
    message = EmailMessage()
    message['From'] = os.environ['MAIL_FROM']
    message['To'] = to
    message['Subject'] = subject
    message.set_content(text)

    host = os.environ['SMTP_HOST']
    port = int(os.environ.get('SMTP_PORT') or 587)
    context = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=20, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
    with server:
        if port != 465:
            server.starttls(context=context)
        if os.environ.get('SMTP_USER'):
            server.login(os.environ['SMTP_USER'], os.environ.get('SMTP_PASSWORD', ''))
        server.send_message(message)
