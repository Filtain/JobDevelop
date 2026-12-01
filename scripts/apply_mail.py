"""Single-recipient SMTP submission with exact preview and a durable delivery reservation."""
from email.message import EmailMessage
from email.utils import make_msgid
import getpass
import hashlib
from contextlib import closing
import mimetypes
import re
import smtplib
import subprocess
import sqlite3
import ssl
import sys
import tempfile
from pathlib import Path

ADDRESS = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
APPLY = re.compile(r'投递|简历|应聘|招聘邮箱|\bcareers?\b|send.{0,30}(resume|résumé|cv)|apply.{0,20}(via|at|to)',re.I)


def contact(job):
    evidence = job.get('application_contact') or {}
    address = evidence.get('email','')
    quote = evidence.get('quote','')
    source = evidence.get('url')
    if not address and not evidence:
        return ''
    if (not ADDRESS.fullmatch(address) or address not in ADDRESS.findall(quote) or not APPLY.search(quote)
            or source not in [s['url'] for s in job['sources']]
            or not any(s['url']==source and s.get('content_verified') for s in job['sources'])):
        raise ValueError('邮箱需要同一已读招聘来源中明确用于简历投递的原文和链接。')
    return address


def compose(sender, recipient, subject, body, attachment, filename=None):
    if not ADDRESS.fullmatch(sender) or not ADDRESS.fullmatch(recipient):
        raise ValueError('请使用单个有效的发件及收件邮箱。')
    if not body.strip() or not subject.strip():
        raise ValueError('请填写主题和正文。')
    data = attachment.read_bytes()
    if not data or len(data)>24*1024*1024:
        raise ValueError('请选择有效简历附件（小于 24 MiB）。')
    msg = EmailMessage()
    msg['From'],msg['To'],msg['Subject'],msg['Message-ID'] = sender,recipient,subject,make_msgid()
    msg.set_content(body)
    kind = mimetypes.guess_type(attachment.name)[0] or 'application/octet-stream'
    msg.add_attachment(data,maintype=kind.split('/')[0],subtype=kind.split('/')[1],filename=Path(filename or attachment.name).name)
    return msg


def ledger(folder):
    db=sqlite3.connect(folder/'applications.sqlite3',timeout=10)
    db.execute('CREATE TABLE IF NOT EXISTS applications(job_id TEXT PRIMARY KEY,recipient TEXT,message_id TEXT,status TEXT,updated_at TEXT DEFAULT CURRENT_TIMESTAMP)')
    return db


def application_statuses(folder):
    if not (folder/'applications.sqlite3').is_file():
        return {}
    with closing(ledger(folder)) as db:
        return dict(db.execute('SELECT job_id,status FROM applications'))


def submit(db, smtp, key, msg):
    # Reserve before DATA. Ambiguous disconnects and crashes need Sent-folder review.
    with db:
        db.execute('INSERT INTO applications(job_id,recipient,message_id,status) VALUES(?,?,?,?)',
                   (key,msg['To'],msg['Message-ID'],'pending'))
    try:
        refused=smtp.send_message(msg)
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)
    except (smtplib.SMTPRecipientsRefused,smtplib.SMTPSenderRefused,smtplib.SMTPDataError):
        with db:
            db.execute('DELETE FROM applications WHERE job_id=?',(key,))
        raise
    except BaseException:
        with db:
            db.execute("UPDATE applications SET status='uncertain' WHERE job_id=?",(key,))
        raise
    with db:
        db.execute("UPDATE applications SET status='sent',updated_at=CURRENT_TIMESTAMP WHERE job_id=?",(key,))


def ask(label, secret=False):
    if sys.stdin.isatty():
        return (getpass.getpass(label) if secret else input(label)).strip()
    if sys.platform != 'darwin':
        raise ValueError('请在交互终端打开邮件投递。')
    mode = ' with hidden answer' if secret else ''
    script = ('on run argv\nreturn text returned of (display dialog (item 1 of argv) '
              'default answer ""'+mode+' with title "JobDevelop 邮件投递")\nend run')
    result=subprocess.run(['osascript','-e',script,label],capture_output=True,text=True)
    if result.returncode:
        raise ValueError('用户已取消投递。')
    return result.stdout.rstrip('\n')


def confirm_preview(preview,recipient):
    prompt=f'确认发往 {recipient}，请输入完整收件邮箱，留空取消：'
    if sys.stdin.isatty():
        print(preview,flush=True)
        return ask(prompt)==recipient
    if sys.platform != 'darwin':
        raise ValueError('请在交互终端打开邮件投递。')
    with tempfile.TemporaryDirectory(prefix='jobdevelop-mail-') as tmp:
        path=Path(tmp)/'邮件预览.txt'
        path.write_text(preview,encoding='utf-8')
        subprocess.run(['open','-t',str(path)],check=True,capture_output=True)
        return ask('请在文本窗口核对邮件、正文和附件。\n'+prompt)==recipient


def send_interactive(folder,job,key,resume,subject,body,filename=None):
    recipient=contact(job)
    if not recipient:
        raise ValueError('请选择有明确投递邮箱及已读招聘来源的岗位。')
    with closing(ledger(folder)) as db:
        prior=db.execute('SELECT status FROM applications WHERE job_id=?',(key,)).fetchone()
        if prior:
            raise ValueError('已有投递记录 '+prior[0]+'，请核对已发送邮件。')
        sender=ask('发件邮箱：')
        msg=compose(sender,recipient,subject,body,resume,filename)
        preview=(f"岗位：{job['company']} · {job['title']}\n收件人：{recipient}\n"
                 f"邮箱来源：{job['application_contact']['url']}\n主题：{subject}\n"
                 f"正文：\n{body}\n附件：{resume.resolve()}\n"
                 f"发出的文件名：{next(msg.iter_attachments()).get_filename()}\n附件 SHA256：{hashlib.sha256(next(msg.iter_attachments()).get_payload(decode=True)).hexdigest()}")
        if not confirm_preview(preview,recipient):
            print('已取消。');return
        known={'gmail.com':'smtp.gmail.com','qq.com':'smtp.qq.com','163.com':'smtp.163.com','126.com':'smtp.126.com','outlook.com':'smtp-mail.outlook.com'}
        host=known.get(sender.rsplit('@',1)[1].lower()) or ask('邮箱提供商的 SMTP 主机：')
        port=int(ask('SMTP 端口（465 SSL / 587 STARTTLS，默认 465）：') or '465')
        ctx=ssl.create_default_context()
        if port not in (465,587):
            raise ValueError('支持 465 或 587 端口。')
        with (smtplib.SMTP_SSL(host,port,context=ctx,timeout=30) if port==465 else smtplib.SMTP(host,port,timeout=30)) as smtp:
            if port==587:
                smtp.starttls(context=ctx)
            smtp.login(sender,ask('邮箱应用密码 / SMTP 授权码（输入隐藏）：',secret=True))
            submit(db,smtp,key,msg)
        print('邮件服务器已接受本次投递。')
