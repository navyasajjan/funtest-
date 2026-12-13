# **Implementation Plan: Universal AI Application Discovery & Autonomous Functional Testing Platform**

**Objective:** Transform your existing `funtest/` engine into a platform that can understand, explore, map and functionally test different applications without hardcoded application-specific workflows.

The platform should support websites, web applications, Android APKs, physical Android/iOS devices, desktop applications and supported hardware environments.

The key is to build this incrementally without breaking your existing Playwright functionality.

## **1. Target architecture**

**USER INPUT**

URL · APK · Device · Application · Credentials · Testing instructions

**Universal Application Connector**

Web

Playwright

Android

Appium / ADB

iOS / Devices

XCUITest / Adapters

**AI APPLICATION UNDERSTANDING ENGINE**

Visual understanding · DOM · Accessibility · State detection · Reasoning

**AUTONOMOUS DISCOVERY ENGINE**

Onboarding → Exploration → Feature discovery → Navigation mapping → Validation

**DYNAMIC APPLICATION KNOWLEDGE STORE**

Screens · Elements · Features · Navigation graph · Evidence · Discovery versions

**FUNCTIONAL TESTING ENGINE**

Test generation → Execution → Assertions → Evidence → Reporting

## **2. Development phases**

I recommend 10 implementation phases.

**Phase 0 — Existing codebase audit**

First priority

Inspect existing funtest modules, dependencies, execution flow and current capabilities.

# **01**

**Phase 1 — Universal connector architecture**

Create a common interface for browser, Android, iOS and other supported environments. Preserve the existing Playwright implementation.

# **02**

**Phase 2 — Observation engine**

Collect screenshots, DOM, accessibility trees, UI hierarchy, interactive elements and environment state.

# **03**

**Phase 3 — AI understanding and onboarding**

Recognize login, pop-ups, advertisements, consent, language selection, onboarding and application home screens.

# **04**

**Phase 4 — Autonomous exploration**

Navigate the application, identify features, interact with elements, verify transitions and avoid repeated exploration.

# **05**

**Phase 5 — Dynamic application memory**

Persist discoveries in PostgreSQL, JSONB and object storage. Build navigation graphs and versioned application profiles.

# **06**

**Phase 6 — Functional testing integration**

Generate test scenarios from discovered features and execute them using verified locators and deterministic assertions.

# **07**

**Phase 7 — Android and APK support**

APK installation, device connection, onboarding, screen discovery, touch interactions and Android TV remote support.

# **08**

**Phase 8 — iOS, desktop and hardware**

Add platform adapters, physical device connections and hardware-specific observation and control.

# **09**

**Phase 9 — Dashboard and production readiness**

Discovery Studio, live execution, application maps, session management, logs, security and reliability testing.

# **10**

## **3. Technology stack**

Use these as the initial choices, not mandatory dependencies for every platform.

| Layer                | Recommended technology                 |
| -------------------- | -------------------------------------- |
| Backend              | Python + FastAPI                       |
| Web automation       | Playwright                             |
| Android              | Appium + UIAutomator2 + ADB            |
| iOS                  | Appium + XCUITest                      |
| AI reasoning         | OpenAI / Claude through model router   |
| Visual understanding | Multimodal AI + computer vision        |
| Database             | PostgreSQL + JSONB                     |
| Navigation graph     | PostgreSQL initially; Neo4j optionally |
| Semantic memory      | pgvector optionally                    |
| Background jobs      | Redis + Celery or equivalent           |
| Evidence storage     | S3-compatible object storage           |
| Frontend             | Existing React application             |
| Real-time updates    | WebSockets                             |

## **4. Dynamic discovery: expected behaviour**

This is the core functionality that needs to work before moving to extensive platform support.

For every application, the engine should dynamically:

1. Connect to the application.
2. Identify the available observation and interaction capabilities.
3. Observe the current screen.
4. Understand what the screen represents.
5. Decide whether onboarding is required.
6. Handle supported onboarding interactions.
7. Reach the main application.
8. Discover navigation elements.
9. Explore individual features.
10. Record screens, elements and transitions.
11. Verify discovered functionality.
12. Save the application map.
13. Generate functional test scenarios.

The discovery engine must have configurable limits for maximum screens, actions, execution time and exploration depth. It should also detect loops and ask for help when blocked.

## **5. Dynamic storage design**

Do not create separate code or tables for each application.

Every application should have its own dynamically generated profile.

**Application Profile**

Application ID

APP-001

Platform

**Web / Android / iOS**

Discovery version

**v1.0**

**Dynamically stored knowledge**

- Application metadata
- Screens and screen states
- Interactive elements
- Features and functionality
- Navigation relationships
- Verified locators
- Screenshots and recordings
- Confidence and verification status
- Discovery history
- Generated test cases

One important requirement: store credentials in a secrets manager, never in the application map or ordinary discovery logs.

## **6. Acceptance criteria for each phase**

Before moving to the next phase, verify the following:

| Phase | Completion criteria                                                   |
| ----- | --------------------------------------------------------------------- |
| 0     | Existing functionality documented and regression baseline established |
| 1     | Web connector works through common interface                          |
| 2     | Screens and interactive elements collected reliably                   |
| 3     | AI handles previously unseen onboarding screens                       |
| 4     | AI explores features without repeatedly visiting the same screens     |
| 5     | Application knowledge survives restarts and can be versioned          |
| 6     | Existing functional tests can consume discovery results               |
| 7     | An Android APK can be explored and mapped                             |
| 8     | Additional platform adapters work on actual devices                   |
| 9     | User can manage and observe discovery through dashboard               |

## **7. First implementation sprint**

Don't ask Claude Code to implement all ten phases at once. Start with a controlled refactor.

**Implementation checklist**

0/10 completed

Audit the existing funtest/ codebase and document current modules.

Identify existing Playwright discovery and execution functionality.

Create a platform-independent connector interface.

Adapt the existing Playwright engine to the new interface without breaking existing tests.

Implement a standardized observation format for DOM, screenshots and accessibility information.

Create the AI model router and structured observation/action response.

Implement the observe → understand → act → verify loop.

Run the first discovery against an approved OTT web application.

Persist discovered screens, elements and transitions in PostgreSQL.

Validate that the existing functional testing engine can consume the saved discovery.

&#x20;Copy checklist

## **8. What NOT to do**

- Don't rewrite your existing Playwright engine.
- Don't hardcode Aha or ManoramaMAX workflows.
- Don't store application-specific selectors in Python constants.
- Don't make every action dependent on an AI model.
- Don't treat an AI-generated element name as verified functionality.
- Don't start iOS, desktop and hardware development before the universal abstraction works.
- Don't mark an application as fully discovered merely because all visible buttons were clicked.

## **9. Definition of the finished product**

A user should be able to open your platform and do something as simple as:

## **New Application Discovery**

Illustrative target interface

Application type

Website / Web application

Android APK

Physical Android device

iOS application

Desktop / Hardware

Application URL, APK path or device identifier

Discovery objective

Discover the entire application

&#x20;Copy discovery configuration

The platform then autonomously understands the application, builds its knowledge base and prepares it for functional testing.

**My recommendation:** Make Phase 0 through Phase 6 your immediate development milestone. Your existing Playwright engine should remain the first working connector. Once the universal discovery engine is proven on multiple web applications, add Android APK support. This gives you a genuinely extensible architecture rather than a collection of platform-specific automation scripts.