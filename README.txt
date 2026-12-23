INSTITUTE ACCOUNTS - ONLINE (Render + MongoDB Atlas)

A) MongoDB Atlas  (https://www.mongodb.com/cloud/atlas)
 1. Sign up and create a FREE cluster (pick a region near India, e.g. Mumbai or Singapore).
 2. Database Access: add a database user with a long password (letters and numbers only).
 3. Connect > Drivers > Python: copy the connection string and put your password in place of <db_password>.

B) GitHub  (https://github.com)
 1. New repository, choose PRIVATE.
 2. "Add file > Upload files": upload app.py, index.html, requirements.txt, .gitignore.
    Never upload accounts.db, old-entries.json, backups or passwords.

C) Render  (https://render.com)
 1. New > Web Service > connect the repository.
 2. Language: Python 3     Instance type: Free
    Build command: pip install -r requirements.txt
    Start command: python app.py
 3. Environment variables:
      MONGODB_URI = the connection string from step A3
      SETUP_CODE  = a secret of at least 8 characters that you choose
 4. Deploy. In the service, open Connect > Outbound and copy the IP ranges.

D) Atlas > Network Access: add each of those IP ranges. Then redeploy on Render.

E) Open your https://....onrender.com address, create the admin (needs SETUP_CODE),
   then add staff users.

Move old data: on your computer run
   python3 export_old.py ~/InstituteAccounts/accounts.db
then in the online app (admin) choose old-entries.json under "Restore / import".

Backup: press "Download backup" at least once a week.
