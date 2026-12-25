import os
import subprocess
from core import ROOT, initialize

initialize()
cert, key = str(ROOT/'server.crt'), str(ROOT/'server.key')
if not os.path.isfile(cert) or not os.path.isfile(key):
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','365',
                    '-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost,IP:127.0.0.1',
                    '-keyout',key,'-out',cert],check=True)
os.execlp('gunicorn','gunicorn','--threads','10','--timeout','600','-b','0.0.0.0:8443',
          '--certfile',cert,'--keyfile',key,'api:app')
