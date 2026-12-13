Yes. I searched GitHub for projects that do exactly this: **autonomous functional testing where you provide an application URL or APK, an AI agent explores the application, generates test cases, executes them, and reports failures.**
I want to build a **fully autonomous AI Functional Testing Platform**.

The user should be able to provide any of the following:
- Website URL
- Web application ID / application details
- Login credentials (username and password)
- OTP when required (allow manual OTP entry or approved OTP integration)
- Android APK

The system should automatically:

1. Explore all screens, pages, tabs, buttons, menus and navigation.
2. Log in and navigate authenticated applications.
3. Understand application functionality and user journeys.
4. Automatically generate comprehensive functional test cases.
5. Execute all generated test cases without manually writing scripts.
6. Verify actual functionality, not just successful clicks.
7. Detect bugs, crashes, broken navigation, video playback failures, buffering, freezes, black screens, audio and subtitle issues.
8. Capture screenshots, execution videos, logs and evidence.
9. Generate detailed test reports with PASS, FAIL, BLOCKED and INCONCLUSIVE statuses.

**Goal:** Provide a URL or APK, authenticate using credentials/OTP when needed, and let AI independently explore, understand, generate test cases, execute, verify and report.

First research existing GitHub repositories and identify reusable open-source solutions. Compare them against our existing `funtest/` engine and integrate useful capabilities without rebuilding existing functionality or breaking working features.

Do a complete codebase and repository assessment before making changes. 
I found several relevant repositories. Some are surprisingly close to what you're building at YuppTV.

The important distinction is that you don't just want Playwright automation. You want an **Autonomous AI QA Agent** that behaves like a human tester.

# 1. Best GitHub repositories

These are the ones I'd investigate first.

## A. Autonomous testing from a URL

### 1. [AutonomousQA Agent – GitHub](https://github.com/iklymchuk/autonomous-qa-agent?utm_source=chatgpt.com)

**One of the closest matches to your requirement.**

Give it a website URL. It:

- Crawls the website.
- Discovers pages and interactive elements.
- Understands the DOM.
- Uses GPT-4o-mini to infer user flows.
- Generates executable Playwright test cases.
- Executes the generated tests.
- Captures screenshots and Playwright traces.
- Produces HTML and JSON reports.
- Classifies failures by severity.

**Input:** Website URL  
**Output:** Generated test cases + execution + QA report.

This is worth examining for your web functional-testing engine. Note that it is a relatively small project, so assess its reliability before adopting it. [GitHub](https://github.com/iklymchuk/autonomous-qa-agent)

### 2. [Explorbot – GitHub](https://github.com/testomatio/explorbot?utm_source=chatgpt.com)

This is particularly interesting.

It focuses on exploratory browser testing.

Its workflow:
1. Give it a URL and testing goal.
2. Research the website.
3. Map the page and elements.
4. Generate test scenarios.
5. Execute actions.
6. Verify results.
7. Save passing flows as reusable tests.
8. Generate reports and screencasts.

The interesting part is that it explores applications rather than simply replaying predefined test scripts.

This is something I'd compare with your existing Functional Tests engine. [GitHub](https://github.com/testomatio/explorbot/)

### 3. [Autospec – GitHub](https://github.com/zachblume/autospec?utm_source=chatgpt.com)

Another close match.

Features:
- Give it a URL.
- AI explores the application.
- Generates test specifications.
- Uses visual and language-model reasoning.
- Executes tests.
- Produces reusable Playwright test files.

It can use visual understanding to judge whether an interaction behaved correctly.

Repository: [Autospec](https://github.com/zachblume/autospec?utm_source=chatgpt.com)

---

# 2. APK + URL autonomous testing

This is particularly important because you want to support both Android applications and websites.

### 4. [Astra – GitHub](https://github.com/Echoxiawan/Astra?utm_source=chatgpt.com)

**One of my strongest recommendations for mobile testing.**

Astra supports:

| Capability | Supported |
|---|---|
| Android APK testing | Yes |
| iOS testing | Yes |
| Web testing | Yes |
| Natural-language test cases | Yes |
| AI-based screen understanding | Yes |
| Automatic UI interaction | Yes |
| Test execution | Yes |
| Test script generation | Yes |
| Screenshots and execution logs | Yes |

Technology:
- Appium 2
- Playwright
- Python
- Pytest
- AI models

It uses AI to understand screens, locate elements and execute test steps.

Successful AI executions can also produce standalone automation scripts.

This is a strong candidate for your Android testing engine. [GitHub](https://github.com/Echoxiawan/Astra)

### 5. [Veta – GitHub](https://github.com/Vip3r-MC/Veta?utm_source=chatgpt.com)

This one is especially interesting because its stated workflow accepts:

- Android APK.
- Web domain.
- Optional testing instructions.

Its architecture uses autonomous AI agents and Android instances.

It focuses on:
- Visual testing.
- Functional testing.
- Accessibility testing.
- Android UI interactions.
- Screenshots and video evidence.
- Automated test execution.

It is a relatively early-stage project, so I'd treat it as an architecture reference rather than assume production readiness.

**Worth investigating for your APK-upload functionality.** [GitHub](https://github.com/Vip3r-MC/Veta)

### 6. [AgenTest – GitHub](https://github.com/arjun-vegeta/agenTest?utm_source=chatgpt.com)

Another interesting mobile testing project.

It allows an AI coding agent to:
- Connect to an Android emulator.
- Understand the UI tree.
- Generate testing steps.
- Tap buttons.
- Enter text.
- Swipe.
- Execute assertions.
- Identify failures.

It is useful for exploring how an AI agent can interact with Android applications without requiring manually written test IDs.

---

# 3. Most interesting for YuppTV: Smart TV + OTT testing

This is where I found something particularly relevant.

### 7. [Mozark Optics Framework – GitHub](https://github.com/mozarkai/optics-framework?utm_source=chatgpt.com)

**I would put this near the top of your evaluation list.**

Unlike most repositories that focus exclusively on websites or Android applications, Optics supports multiple platforms.

| Platform | Support |
|---|---|
| Android | Yes |
| iOS | Yes |
| Web | Yes |
| Android TV | Yes |
| Samsung Tizen TV | Yes |
| LG webOS TV | Yes |
| Bluetooth devices | Yes |

Features:
- UI automation.
- Cross-platform testing.
- OCR-based element identification.
- Image-based element identification.
- Self-healing locators.
- CSV/YAML test definitions.
- AI-agent integration through MCP.

Why it matters:

Your YuppTV monitoring scope includes Android TV, Samsung TV, LG TV, web and mobile.

Most autonomous QA repositories don't cover this entire device ecosystem.

Optics provides a potential foundation for multi-platform functional testing.

However, don't assume it provides complete AI-generated OTT playback validation out of the box. That needs separate evaluation. [GitHub](https://github.com/mozarkai/optics-framework)

---

# 4. Comparison: Which repositories should you study?

| Repository | Website URL | APK | AI test generation | Automatic execution | Smart TV |
|---|---|---|---|---|---|
| AutonomousQA Agent | Yes | No | Yes | Yes | No |
| Explorbot | Yes | No | Yes | Yes | No |
| Autospec | Yes | No | Yes | Yes | No |
| Astra | Yes | Yes | AI-assisted | Yes | No |
| Veta | Yes | Yes | Yes | Yes | No |
| AgenTest | Via Android | Android app | AI-assisted | Yes | No |
| Optics | Yes | Yes | Via AI/MCP | Yes | Yes |

These are feature-level comparisons based on the repositories' documented capabilities, not independent verification of every feature.

---

# 5. What I think your actual product should do

I would approach this as an autonomous functional-testing platform.

Imagine the following workflow:



### Step 1: Application input

User provides:

- Website URL.
- Android APK.
- Application credentials.
- Platform/device selection.

### Step 2: Automatic discovery

The system independently explores the application.

For a website:
- Opens the homepage.
- Discovers tabs.
- Discovers buttons.
- Opens menus.
- Visits different pages.
- Opens cards.
- Identifies forms.
- Identifies navigation flows.
- Identifies video players.

For an APK:
- Installs the application.
- Launches it.
- Inspects the UI hierarchy.
- Identifies interactive elements.
- Navigates different screens.
- Identifies user journeys.

### Step 3: Automatic test-case generation

This is where AI should contribute.

For example, suppose you provide an OTT application.

The AI generates:

| Test ID | Test case | Expected result |
|---|---|---|
| TC001 | Launch application | App opens successfully |
| TC002 | Login | User logs in |
| TC003 | Open Movies | Movie catalogue loads |
| TC004 | Open a movie | Movie details appear |
| TC005 | Click Play | Video starts |
| TC006 | Pause video | Video pauses |
| TC007 | Resume video | Playback resumes |
| TC008 | Change audio language | Selected audio plays |
| TC009 | Enable subtitles | Subtitles appear |
| TC010 | Seek forward | Playback advances |
| TC011 | Navigate back | Previous screen appears |
| TC012 | Open Live TV | Channel loads |
| TC013 | Switch channels | New channel plays |

The system should generate these dynamically based on what it discovers.

### Step 4: Automatic execution

The execution engine performs the tests.

For example:

```text
TEST: Open Movie

1. Locate Movies tab
2. Click Movies
3. Wait for catalogue
4. Verify catalogue visibility
5. Select a movie
6. Open details
7. Click Play
8. Wait for playback

RESULT: PASS
```

### Step 5: Intelligent verification

This is extremely important.

A button being clickable doesn't mean the feature works.

For OTT, you need to verify:

| Function | Verification |
|---|---|
| Button | Click succeeds and expected action occurs |
| Navigation | Correct page opens |
| Video | Actual playback starts |
| Buffering | Buffering events and duration |
| Black screen | Video frames are actually rendered |
| Audio | Audio output is detected |
| Subtitles | Subtitle tracks render correctly |
| Audio language | Selected track actually changes |
| Channel switching | New channel starts playing |
| Login | Authentication succeeds |
| API | Requests and responses are valid |

This is where you need more than ordinary Playwright automation.

---

# 6. My recommendation for your existing Functional Tests engine

I would NOT replace your existing implementation.

You already have a Functional Tests engine with Playwright-based web discovery and Android automation.

Instead, study and selectively integrate these:

| Existing requirement | Repository to study |
|---|---|
| Automatic website discovery | Explorbot |
| AI test-case generation | AutonomousQA Agent |
| Visual understanding | Autospec |
| Android APK automation | Astra |
| Autonomous Android exploration | Veta |
| Smart TV automation | Optics Framework |

### Suggested architecture

```text
             FUNCTIONAL TESTING PLATFORM
                         |
                APPLICATION INPUT
                         |
                 URL / APK UPLOAD
                         |
                DISCOVERY ENGINE
                         |
              AI EXPLORATION AGENT
                         |
              ELEMENT IDENTIFICATION
                         |
                TEST GENERATION
                         |
                TEST CASE ENGINE
                         |
              EXECUTION ORCHESTRATOR
                         |
          +--------------+--------------+
          |              |              |
       Playwright      Appium        Optics
          |              |              |
         Web          Android        Smart TV
          |              |              |
          +--------------+--------------+
                         |
                 RESULT VERIFICATION
                         |
                  BUG CLASSIFICATION
                         |
                  EVIDENCE CAPTURE
                         |
                   QA DASHBOARD
```

## 7. One important thing: Don't confuse AI with automation

I would divide the responsibilities:

**Playwright / Appium**
- Clicking buttons.
- Opening tabs.
- Navigating pages.
- Filling forms.
- Interacting with players.
- Capturing browser events.

**AI Agent**
- Understanding the application.
- Deciding what to test.
- Generating test cases.
- Exploring unexpected paths.
- Understanding screenshots.
- Evaluating whether the observed result matches the expected behavior.

**Specialized media verification**
- Detecting actual video playback.
- Detecting frozen frames.
- Detecting black screens.
- Detecting audio failures.
- Validating audio and subtitle tracks.

AI should not replace deterministic assertions wherever those are available.

---

# My final verdict

If I were evaluating repositories for your YuppTV project, my priority would be:

1. **Optics Framework** – cross-platform and Smart TV testing.
2. **Explorbot** – autonomous exploratory testing.
3. **Astra** – Android APK and mobile automation.
4. **AutonomousQA Agent** – URL-to-test-case generation.
5. **Autospec** – AI-driven exploration and reusable Playwright tests.
6. **Veta** – autonomous APK testing architecture.

**The important finding:** There are open-source projects that already implement significant parts of what you're building. However, I haven't found one verified repository that provides complete, production-ready autonomous testing across websites, APKs, Android TV, Samsung TV, LG TV, and OTT-specific playback/audio/subtitle validation in one integrated package.

I would study these projects before writing more code.

**My suggestion for the next step:** Compare your existing `funtest/` engine against Optics, Explorbot, Astra and Autospec at the code and architecture level. Identify what you can reuse, what you should integrate, and what you still need to build. That will prevent you from rebuilding functionality that already exists.