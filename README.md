# **SceneScribe**

SceneScribe is a local web application built with Python and Django. It lets the user upload a video file and get a time-ordered text transcript of its content.

The application does not only turn spoken words into text. It combines two kinds of information:

1. **Speech Transcription:** the spoken words extracted from the video, with approximate timestamps for each speech segment.
2. **Visual Description:** a short description of what appears on screen, at roughly 10 second intervals, plus a description of significant visual changes.

Both are merged into a single text ordered by time, so that scene descriptions appear inside square brackets while spoken words stay unmarked.

An example of the output:

```plaintext
[00:03] Hello, welcome to the demonstration.
[00:10] [A person walks into the room and places a bag on the table.]
[00:14] Today I will show you how the device works.
```

The application is designed for local use by a single user. It requires no account and no deployment to the internet.

## **Videos**

### **Demo recording**

https://github.com/user-attachments/assets/cfe3515d-acbe-4db7-aced-54cc72e3455b

`scenescribe-demo.mp4`, 1:48 long. It shows the complete path: choosing a video, starting processing, the upload and analysis stages, the transcript appearing, then saving it to a TXT file. The narration in the recording is what NVDA itself announces during use, not a separate commentary recorded over it.

- `scenescribe-demo.srt`: the captions in SubRip format.
- `scenescribe-demo.vtt`: the captions in WebVTT format.
- The full text of the recording is at the end of this file, so it can be read without playing the video.

The videos play inside the page itself. The text under each video, and the full text of the recording at the end of this file, are both readable directly without playing anything.

### **Video.mp4**

https://github.com/user-attachments/assets/c3671321-3172-4bf7-ac14-082a00275426

A 52 second video at 1280×720, used as input to the application. The text below is what SceneScribe actually produced for it: the spoken words as they were said, and descriptions of the scenes in square brackets, ordered together on one timeline.

```plaintext
[00:00] [A black screen.]
[00:01] [A close up of a snowy mountain peak.]
[00:05] [A young woman walking up a snowy mountain.]
[00:11] [A closeup of an older man with tattoos, then a closeup of the woman.]
[00:11] What brings you to the land of the Gatekeepers?
[00:18] [Various shots of the woman running through a destroyed city and fighting a dragon.]
[00:18] I'm searching for someone.
[00:36] [The woman walking alone through a desert.]
[00:36] A dangerous quest for a unknown hunter. I've been alone for as long as I can remember.
```

### **Video 2.mp4**

https://github.com/user-attachments/assets/94bfc214-da20-47e6-a9d7-a13391dd9df4

A video 1:30 long at 640×480, used as a second input. The text below is what SceneScribe produced for it.

```plaintext
[00:00] [An animated title screen displays produced by Archer Productions incorporated.]
[00:00] produced by Archer Productions incorporated.
[00:04] [An animated turtle shell is on the ground, with its eyes peeking out.]
[00:04] Hey, Bert, come on out and meet all these nice people, please?
[00:14] [Bert the turtle comes out of his shell, wearing a hat and bowtie.]
[00:14] All right. We really can't blame you. You see, Bert is a very, very careful fellow.
[00:21] When there's danger, this is the way he keeps from being hurt. Sometimes it even saves his life.
[00:22] [A teacher stands in front of a classroom of children seated at desks.]
[00:26] That's why these children are practicing to duck and cover just as you do in your school.
[00:31] We all know the atomic bomb is very dangerous, since it may be used against us, we must get ready for it.
[00:32] [The teacher talks to the class, and students duck under their desks.]
[00:39] Just as we are ready for many other dangers that are around us all the time.
[00:40] [Smoke and dark clouds roll across the screen.]
[00:43] [A fireman slides down a pole at a station and gets into a fire truck.]
[00:43] Fire is a danger. It can burn whole buildings if someone is careless. But we are ready for fires.
[00:54] [A police officer directs traffic on a busy city street.]
[00:54] We have a fine fire department to put out the fire, and you have fire drills in your school so you know what to do.
[00:59] Automobiles can be dangerous, too. They sometimes cause bad accidents, but we're ready.
[01:00] [A traffic light changes, and children cross the street under police supervision.]
[01:05] We have safety rules that car drivers and people who are walking must obey.
[01:10] [Children walk down a sidewalk past a streetcar.]
[01:10] Now we must be ready for a new danger, the atomic bomb.
[01:14] First, you have to know what happens when an atomic bomb explodes.
[01:19] [The teacher stands in front of the classroom, and students listen attentively.]
[01:19] You will know when it comes. We hope it never comes, but we must get ready.
[01:24] It looks something like this.
[01:25] [A landscape view of trees is suddenly hit by a blinding flash of white light.]
[01:25] There is a bright flash, brighter than the sun, brighter than anything you've ever seen.
```

## **Upload and processing controls**

- Choosing the video from the file dialog with the Upload video button.
- Drag and drop is supported as an additional way to choose the video.
- A real upload percentage during the upload, calculated from the data the browser has actually sent.
- Starting processing with the Transcribe video button.
- `Ctrl + Enter` starts processing.
- The actual processing stages are shown: uploading the video to Gemini, waiting for it to be prepared, analysing its content, and formatting the result.
- Clear error messages when something goes wrong, instead of a generic message that hides the cause.

## **Working with the transcript**

Once processing finishes successfully, the user can:

- Read the resulting text directly on the page.
- Copy the whole text with Copy transcript.
- Save the text to a TXT file with Download Transcript as a TXT file.

The saved file uses UTF-8 encoding, with a sensible name derived from the original video file name.

## **Application settings**

The Settings page controls:

- Gemini API keys.
- The Gemini model in use.
- The custom analysis prompt.
- An optional sound notification when processing completes.

## **Stack**

The technologies were chosen to be simple and direct, to avoid complicating the project with components it does not need.

**Backend:**

- Python 3.12 or later.
- Django 6.1.4.

**Frontend:**

- Django Templates.
- HTML.
- CSS.
- Vanilla JavaScript.

**AI integration:**

- Gemini API.
- Google Gen AI Python SDK (`google-genai`) version 3.12.0.

**Database:**

- SQLite, using the Django default.

The project needs no React, Node.js, Redis, Celery, Docker or FFmpeg.

## **Why Gemini alone?**

Instead of using one service for speech to text and another for analysing images and scenes, SceneScribe relies on Gemini to analyse the audio and the video together.

That choice reduces the number of services and external dependencies, and keeps development and maintenance simpler.

The video is sent to Gemini, and the model is asked to return structured JSON containing the speech events, the visual events and their timestamps.

The application then validates, orders and formats that data locally.

Choosing a single model does not mean the accuracy is guaranteed. The quality of the transcription, the timestamps and the visual description still depends on the capabilities of the model and on the video sent to it.

## **Project layout**

The project consists of the following main files and folders:

The database `db.sqlite3`, the `tmp_media/` folder, the local settings file `local_settings.json` and the `.env` file are all excluded from the repository through `.gitignore`, because they are created locally and may contain keys.

```plaintext
scenescribe/
├── manage.py
├── requirements.txt
├── .gitignore
├── README.md
│
├── config/
│   ├── __init__.py
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
│
├── transcriber/
│   ├── __init__.py
│   ├── apps.py
│   ├── urls.py
│   ├── views.py
│   ├── forms.py
│   ├── validators.py
│   ├── prompts.py
│   ├── formatting.py
│   ├── gemini_client.py
│   ├── services.py
│   ├── settings_store.py
│   ├── jobs.py
│   └── tests.py
│
├── templates/
│   ├── base.html
│   └── transcriber/
│       ├── index.html
│       └── settings.html
│
└── static/
    ├── css/
    │   └── style.css
    └── js/
        ├── app.js
        └── settings.js
```

### **What the main files do**

- `config/settings.py`: Django settings and the project's own settings, including the default model, the available models and the file limits.
- `views.py`: receives user requests and returns the right responses.
- `forms.py`: the application settings forms and validation of their input.
- `validators.py`: validates video files, their formats, sizes and contents.
- `gemini_client.py`: talks to the Gemini API, uploads and analyses files, and handles service errors.
- `prompts.py`: the default analysis instructions, the mandatory instructions, and the JSON schema requested from the model.
- `services.py`: coordinates the video processing stages and the connection between the application's parts.
- `formatting.py`: validates the Gemini response, normalises the events, orders them by time and formats the final text.
- `settings_store.py`: reads and saves user settings and manages API keys.
- `jobs.py`: manages processing jobs and the state of each job inside the application.

On the interface side, the HTML templates build the pages, CSS styles them, and JavaScript runs the upload interactions, the progress display, starting processing, and handling the resulting text.

## **Supported video formats**

The application supports:

- MP4
- M4V
- MOV
- WebM
- AVI
- WMV
- FLV
- MPG
- MPEG
- 3GP

The current maximum file size is **100 MB**.

The application checks the file extension, its size and its internal signature, to confirm that its content matches the declared video format.

## **Installing and running on Windows**

### **Requirements**

- Windows.
- Python 3.12 or later.
- An internet connection for the Gemini API.
- A valid Gemini API key.

### **Getting the project**

```bat
git clone https://github.com/mo104/scenescribe.git
cd scenescribe
```

Or download the project as a ZIP from the green Code button on the repository page, unzip it, and enter the `scenescribe` folder.

### **Installing dependencies**

```bat
pip install -r requirements.txt
```

### **Setting up the database and running the application**

```bat
python manage.py migrate
python manage.py runserver
```

Once the server is running, open this address in the browser:

```plaintext
http://127.0.0.1:8000/
```

## **Using the application**

1. Open the main page.
2. Select Upload video and choose a video file from your machine.
3. Once the video is selected, select Transcribe video or use the `Ctrl + Enter` shortcut.
4. The application shows the percentage uploaded to the local server.
5. It then starts uploading the video to Gemini, and waits for it to be prepared.
6. Gemini analyses the audio and the visual content together.
7. The application validates the response and orders the events by time.
8. The final transcript appears on the page.

The text can then be copied or saved to a TXT file.

If an error occurs during processing, the application shows a message explaining the cause as far as it can. The selected file stays available for another attempt as long as it is still in the application's state.

## **Gemini API settings**

### **Multiple API keys**

The application supports more than one Gemini API key.

Keys can be entered in one field, separated by commas:

```plaintext
API_KEY_1, API_KEY_2, API_KEY_3
```

The application uses the keys in order.

If the current key is rejected because of an authentication problem, a quota limit, or the model not being available to that key, the application moves to the next key and retries the operation with it.

If the keys belong to the same Google project they may share the same quota, so using several keys does not necessarily give independent quotas.

### **Choosing a Gemini model**

The model is chosen from the dropdown on the Settings page.

The default model in the current version is:

```plaintext
gemini-3.5-flash-lite
```

Other models are available in the list. The list and the default model can be changed in:

```plaintext
config/settings.py
```

Make sure the chosen model is available to the API key in use and supports the video and audio analysis capabilities required.

### **Custom analysis prompt**

The application provides a field for editing the analysis instructions sent to Gemini.

The user can change the instructions to alter the style of description or the level of detail, then save them for later processing runs.

A Restore default prompt button restores the default analysis instructions.

Mandatory rules about the response format and the validation of event types are added to the custom instructions, so that editing the text cannot break the structure the application depends on.

### **Completion notification**

The sound played when processing completes can be turned on or off from the Settings page.

It is off by default, and the application does not rely on it alone to tell the user the job has finished.

## **How a video is processed**

Processing runs through a series of stages:

1. Django validates the video file, including its size, format and internal signature.
2. The video is saved temporarily on the machine inside the `tmp_media` folder, under a random file name generated by the application.
3. `GeminiClient` uploads the video to Gemini using the Files API.
4. The application polls the remote file state until it is ready for analysis, or preparation fails, or the timeout is reached.
5. The application sends the video and the analysis instructions to Gemini using the Interactions API.
6. It asks for a structured JSON response containing the speech events, the visual description and their timestamps.
7. The application validates the response and drops invalid events.
8. The events are ordered by time and formatted into a single transcript.
9. The final text is returned to the browser.

The audio and the visual content are processed in a single analysis request to Gemini. There is no separate speech transcription service and no separate image description service.

## **Temporary file handling**

Video files are held locally, temporarily, in this folder:

```plaintext
tmp_media/
```

The application does not use the original file name as a storage path. It generates a random name to avoid file name problems and collisions.

On the normal path, the application deletes the local file once processing ends, whether it succeeded or failed.

It also attempts to delete the copy uploaded to Gemini once it is no longer needed.

Job state is held in memory, so it is lost when the Django server restarts. If the server stops mid-processing, temporary files may remain inside `tmp_media` and can be cleaned up by hand after the server is stopped.

## **Accessibility**

The interface is built to be used with a keyboard and a screen reader, and needs no mouse at any point on the primary path. The whole path was tested, from choosing the video to saving the text, with NVDA on Windows: every step can be completed and every state change is announced.

What is actually implemented in the code:

- Semantic HTML: `header`, `main` and `section`, with `aria-labelledby` on each section and `lang` set on the page.
- A skip link to the main content (Skip to main content) as the first item in the focus order.
- A label tied to every input through `label for`, including the file field.
- Real HTML buttons and links, not clickable `div` elements.
- A visible focus indicator 3 pixels thick through `:focus-visible`, in a contrasting colour.
- Upload progress announced through `role="progressbar"` with `aria-valuenow`, `aria-valuemin`, `aria-valuemax` and `aria-describedby`, with the percentage also written as text beside the bar.
- A status region with `role="status"`, `aria-live="polite"` and `aria-atomic="true"` for every processing stage.
- Error messages inside `role="alert"` with `tabindex="-1"`, with focus moved to them when they appear.
- `aria-keyshortcuts="Control+Enter"` on the start button, and the shortcut genuinely works.
- Focus moved programmatically to the Transcript heading when it appears, then to the text box.
- `dir="auto"` on the resulting text and on error messages, so Arabic and English are read in the right direction.
- The resulting text sits in a `pre` element and can be selected and copied in full.
- Support for `prefers-reduced-motion`, to turn off animation for anyone who asks for that at system level.
- The state of the job is never carried by colour alone, but also by readable text.
- The page works at 200% zoom with no loss of content or function.
- Choosing the file from the file dialog is the primary route, and drag and drop is an optional addition rather than a replacement.

The result: the application works entirely from the keyboard, and is read and operated with NVDA with no obstacles on the primary path.

## **Demo recording transcript**

The text below is what NVDA announced while the screen was being recorded, plus the text that appeared on screen, ordered by time.

```plaintext
[0:00] Skip to main content.
[0:02] SceneScribe. Settings. Heading level 1, SceneScribe.
[0:05] Upload a video, then select Transcribe video, Control+Enter, to get its transcript.
[0:08] Upload video button. Transcribe video button.
[0:11] Open file name. Video 2.
[0:15] SceneScribe. Control+Enter, Transcribe video.
[0:17] Status: uploading video, 0 percent.
[0:19] Preparing video. Uploading video to Gemini, API key 1 of 5.
[0:22] Waiting for video processing, API key 1 of 5.
[0:26] Analyzing video and audio, API key 1 of 5.
[0:34] Transcript ready.
[0:35] Transcript, heading level 2. Copy transcript.
[0:37] Download Transcript as a TXT file.
[0:44] Open file name.
[0:46] Video 2. Select. Transcribe video.
[0:49] Status: uploading video, 0 percent.
[0:52] Preparing video. Uploading video to Gemini, API key 1 of 5.
[0:55] Waiting for video processing, API key 1 of 5.
[1:00] Analyzing video and audio, API key 1 of 5.
[1:04] Transcript ready.
[1:06] Transcript. Copy transcript.
[1:08] A woman climbs a snowy mountain in a heavy coat.
[1:12] Skip to main content. SceneScribe. Settings.
[1:15] Gemini API key. Protected. Show API key.
[1:19] Gemini model. gemini-2.5-flash.
[1:23] Analysis prompt.
[1:25] Transcribe the spoken English words verbatim, in the order they are spoken.
[1:28] Divide speech into short natural segments with start and end timestamps.
[1:31] Preserve the speaker's exact wording.
[1:34] If a passage cannot be understood, write unintelligible instead of guessing.
[1:37] Play a short tone when processing completes. Checked.
[1:41] Save settings.
```
