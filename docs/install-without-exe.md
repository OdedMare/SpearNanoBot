# התקנה בלי קובץ exe (Windows)

<div dir="rtl">

אי אפשר להכניס קובצי `exe` לרשת שלכם? אפשר להרים את האפליקציה מחבילות Python. מכינים קובץ ZIP במחשב שמחובר לאינטרנט, מעבירים אותו, ומדביקים ל-AI שברשת שלכם פרומפט שמתקין ומפעיל.

**אין לכם AI?** הפקודות שבתוך הפרומפטים הן כל ההתקנה. מריצים אותן לפי הסדר ב-Command Prompt.

- **מה נכנס לרשת:** קובץ ZIP אחד, כ-60 מגה, ובו 110 חבילות `whl`. אין בו `exe`. יש בו קובצי `pyd` ו-`dll`, שהם חלק מספריות Python. אם גם הם חסומים, ראו [מאגר pip פנימי](#מאגר-pip-פנימי).
- **מה שונה מתוכנת ההתקנה:** האפליקציה נפתחת בדפדפן ולא בחלון משלה, ואין סמל ליד השעון. השיחות, המיומנויות והכלים זהים.

## מה צריך

**במחשב שברשת שלכם:**

- Windows 10 או 11, ‏64 ביט.
- **Python 3.11 עד 3.14, ‏64 ביט, שכבר מותקן.** Python עצמו הוא קובץ `exe`, ולכן אי אפשר להעביר אותו בדרך הזאת. אם הוא חסר, מבקשים אותו מצוות המחשוב.
- גישה לשרת Ollama, גרסה 0.14 ומעלה, עם מודל שתומך בכלים (tools).

**במחשב עם אינטרנט:** Windows ו-Python 3.11 ומעלה.

## שלב 1: מכינים את החבילה במחשב עם אינטרנט

1. בודקים איזו גרסת Python מותקנת **במחשב שברשת שלכם**, עם הפקודה <code dir="ltr">python --version</code>. החבילה מתאימה רק לגרסה שבחרתם, למשל 3.12.
2. מורידים את [קוד המקור](https://github.com/OdedMare/SpearNanoBot/archive/refs/heads/main.zip) ופותחים את ה-ZIP לתוך <code dir="ltr">C:\src</code>.
3. מעדכנים את השורות שמתחת ל-`My values`, ומדביקים ל-AI. אם שיניתם ערך, ה-AI יתאים גם את הפקודות.

הפרומפטים באנגלית כדי שהפקודות יועתקו בלי שיבושי כיוון. התשובות יהיו בעברית.

</div>

```text
Help me prepare an offline package of a Python app called nanobot.
Reply in Hebrew.

The package goes to a Windows network that does not accept .exe files.

My values:
- Source code folder: C:\src\SpearNanoBot-main
- Python version in the target network: 3.12

How to work:
- The commands below use my example values. Change them if my values are different.
- Use Command Prompt (cmd), not PowerShell.
- If you can run commands, run them yourself. If not, give me one command at a time
  and wait until I paste the output.
- If a step fails, stop and solve it before you continue.

Steps:

1. Open the source code folder:
   cd /d C:\src\SpearNanoBot-main

2. Build the app. This takes a few minutes, because it also builds the web interface:
   python -m pip wheel . --no-deps -w kit

3. Download the libraries for the Python version of the target network.
   If step 2 created a different file name, use that name:
   python -m pip download --only-binary=:all: --platform win_amd64 --python-version 3.12 -c desktop\resources\nanobot\constraints.txt -d kit kit\nanobot_ai-0.5.1-py3-none-any.whl

4. Delete pywin32, the only library with .exe files inside. The app runs without it:
   del kit\pywin32-*.whl

5. Save the list of files for the installation:
   dir /b kit\*.whl > kit\files.txt

6. Check that no .exe file is left. The result must be []:
   python -c "import glob,zipfile; print([n for f in glob.glob('kit/*.whl') for n in zipfile.ZipFile(f).namelist() if n.lower().endswith('.exe')])"

7. Pack everything into one file:
   python -m zipfile -c nanobot-kit.zip kit

At the end, tell me where nanobot-kit.zip is.
```

<div dir="rtl">

הספרייה `pywin32` משמשת רק לסגירת שרתי MCP שרצים על המחשב עצמו. בלעדיה, תהליך של שרת כזה עלול להישאר פתוח אחרי שסוגרים את האפליקציה. שרתי MCP בכתובת רשת לא מושפעים.

## שלב 2: מעבירים לרשת

מעבירים את `nanobot-kit.zip` ושמים אותו ב-<code dir="ltr">C:\nanobot</code>.

## שלב 3: מתקינים ומפעילים

מעדכנים את הכתובת ואת שם המודל, ומדביקים ל-AI שברשת שלכם:

</div>

```text
Help me install and start a Python app called nanobot on this Windows computer.
Reply in Hebrew.

This network has no internet access and does not accept .exe files.
Do not suggest downloading anything. Everything needed is in the package file.

My values:
- Package file: C:\nanobot\nanobot-kit.zip
- Ollama address: http://ollama.example.local:11434
- Model: qwen3:8b

How to work:
- The commands below use my example values. Change them if my values are different.
- Use Command Prompt (cmd), not PowerShell.
- If you can run commands, run them yourself. If not, give me one command at a time
  and wait until I paste the output.
- If a step fails, stop and solve it before you continue.

Steps:

1. Check Python. The version must be the one the package was prepared for,
   and the last word must be AMD64:
   python -c "import sys,platform; print(sys.version, platform.machine())"

2. Unpack the package:
   cd /d C:\nanobot && python -m zipfile -e nanobot-kit.zip .

3. Create a separate Python environment for the app:
   python -m venv C:\nanobot\env

4. Install. This takes a few minutes:
   cd /d C:\nanobot\kit && ..\env\Scripts\python -m pip install --no-index --no-deps -r files.txt

5. Check the model server. The reply must include my model. Copy its name exactly,
   including the part after the colon:
   curl http://ollama.example.local:11434/api/tags

6. Create the file C:\nanobot\site_defaults.json with my values:
   {
     "ollamaUrl": "http://ollama.example.local:11434",
     "model": "qwen3:8b",
     "contextWindowTokens": 32768
   }

7. Start the app. A browser window opens, already signed in:
   set "NANOBOT_SITE_DEFAULTS=C:\nanobot\site_defaults.json" && C:\nanobot\env\Scripts\python -m nanobot webui --yes --detach

8. Ask me to send a message in the browser, and to confirm that I got a reply.

If something goes wrong:
- "is not a supported wheel on this platform" in step 4: the package was prepared for
  a different Python version. Prepare it again with the version from step 1.
- "blocked by group policy": the IT team has to approve programs in C:\nanobot.
- The browser asks for a password: open the app with the command in step 7.
  Typing the address by hand does not sign in.
- The app opens but does not answer: repeat step 5, then read the log:
  C:\nanobot\env\Scripts\python -m nanobot gateway logs
- The address or the model name is wrong: the app reads site_defaults.json only on
  the first start. After that, change them in the app, under Settings > Models.
```

<div dir="rtl">

הערך `contextWindowTokens` צריך להיות זהה להגדרה `OLLAMA_CONTEXT_LENGTH` בשרת. אם יש לכם גם SkillHub או שרתי MCP פנימיים, מוסיפים לקובץ את [השדות שלהם](closed-network-install.md#2-כותבים-את-הכתובות-הפנימיות-בקובץ).

## שימוש יומיומי

סגירת הדפדפן לא עוצרת את האפליקציה. אחרי הפעלה מחדש של המחשב צריך לפתוח אותה שוב.

</div>

```bat
:: Open
C:\nanobot\env\Scripts\python -m nanobot webui --detach

:: Stop
C:\nanobot\env\Scripts\python -m nanobot gateway stop

:: Chat in the terminal
C:\nanobot\env\Scripts\python -m nanobot agent --classic
```

<div dir="rtl">

- **עדכון:** עוצרים את האפליקציה, מכינים חבילה חדשה לפי שלב 1, ומריצים שוב את צעדים 2 ו-4 של שלב 3. בצעד 4 מוסיפים <code dir="ltr">--force-reinstall</code> אחרי `install`. השיחות וההגדרות נשמרות.
- **הסרה:** עוצרים את האפליקציה ומוחקים את <code dir="ltr">C:\nanobot</code>. השיחות וההגדרות נמצאות ב-<code dir="ltr">%USERPROFILE%\.nanobot</code>. מוחקים גם את התיקייה הזאת רק אם לא צריך אותן.

## מאגר pip פנימי

יש ארגונים עם עותק פנימי של PyPI, למשל ב-Artifactory או ב-Nexus. במקרה כזה מעבירים קובץ אחד בלבד, כ-15 מגה, בלי `exe`, ‏`pyd` או `dll`:

1. בשלב 1 מריצים רק את צעדים 1 ו-2, ומעבירים את <code dir="ltr">kit\nanobot_ai-0.5.1-py3-none-any.whl</code> אל <code dir="ltr">C:\nanobot</code>.
2. בשלב 3 מדלגים על צעד 2, ובמקום צעד 4 מריצים:

</div>

```bat
C:\nanobot\env\Scripts\python -m pip install C:\nanobot\nanobot_ai-0.5.1-py3-none-any.whl
```

<div dir="rtl">

הספריות יגיעו מהמאגר הפנימי, אם `pip` במחשב כבר מוגדר לעבוד מולו.

</div>
