# User manual

## Getting started
1. **Create an account.** Register, accept the responsible-use terms, and complete onboarding: pick your main use
   case, a theme and a first model category. You get a personal studio (organization) with plan credits.
2. **Choose how jobs run.** Use the selector in the top bar:

   | Mode | Where the job runs |
   |---|---|
   | **Auto** | Any available GPU |
   | **Cloud** | Shared cloud GPUs |
   | **Local** | Your own GPU, through the desktop app |
   | **Private** | Your organization's servers |

   The quality selector controls speed against identity consistency: **Fast**, **Balanced** or **Max identity**.
3. **Generation is asynchronous.** Progress bars update live. If no GPU is available for the chosen mode, the job
   stays *queued* with a message, and nothing is generated until a GPU picks it up.

## Creating a model (Model Creation)
1. **Choose a category:** Fashion/Instagram Influencer, Corporate, Indian Ethnic, Luxury Fashion, Brand
   Ambassador, E-commerce, or one of your custom categories. Each category pre-fills styling, lighting and
   background.
2. **Set appearance:** gender, age (21–80), and appearance. *Beginner* mode shows the essentials; *Advanced* adds
   face (shape, jawline, eyes, nose, lips…), body, styling and photography controls.
3. **Optionally describe the model** in plain language, then choose the number of candidates, the resolution and
   the aspect ratio.
4. **Generate, then refine:** compare candidates side by side, **Refine** one (a light image-to-image pass), or
   **Regenerate** with a new seed.
5. **Save as model:** pick one or more candidates as identity references. The model gets a permanent ID
   (`HM-XXXXXXXX`).

## Identity Studio
* **References:** approve or unapprove references, set the primary one, or delete them. Only **approved**
  references condition new images.
* **Generate a reference set:** front, three-quarter, profile and full-body views with different expressions.
  The new images arrive *unapproved* for your review.
* **Identity report:** the average and minimum similarity of generated images to the references. Images below
  the threshold are flagged *identity drift*. Consistency is measured, not guaranteed.
* **LoRA training (optional):** needs at least 4 approved references. The adapter attaches automatically and adds
  a new model version.
* **Real people:** using a real person's photo requires a consent record (adult subject plus a signed release),
  verified by a moderator. If consent is revoked or expires, generation with that reference stops.
* **Versions:** every change is versioned, and any version can be restored.

## Photoshoot Studio
Choose a saved model, a scene (studio, outdoor, beach/travel, street, office, home/lifestyle, luxury hotel,
traditional Indian, runway, advertising…), one or more poses, camera angle, framing, lens, lighting, depth of
field, composition, outfit and images per pose. Each pose runs as its own job. **Rerun** reproduces the shoot with
new seeds.

## Clothing & E-commerce Studios
1. **Upload a product:** front image, plus optional back and side views, with its category and SKU. The
   background is removed automatically.
2. **Batch try-on:** select products × models × views (front, back, side), a background and a marketplace format.
3. **Review quality:** every result shows a **garment check** (colour difference against the product, and
   pass/fail). Review flagged images before publishing.
4. **More options:** *Outfit replacement* changes clothing on an existing image. *Colour variations* produces
   recolours of a garment.

## Image Editor
Open an image or upload one. Paint a mask for **inpaint** or **remove object**, expand the canvas for
**outpaint**, or apply background removal or replacement, face refinement, restoration, relighting, upscaling
(×2 or ×4), variations or image-to-image. Crop, resize and format conversion (PNG, JPEG, WebP) happen locally.
Use the before/after slider to compare, and the history panel lists every edit of the image.

## Influencer & Brand Ambassador Studios
* **Influencer personas:** link a saved model and define personality (tone, emoji level), brand positioning,
  visual style, content themes and hashtags.
* **Content tools:** generate on-brand images, content ideas and captions. Captions always include an AI-persona
  disclosure, and sponsored content adds `#ad · Paid partnership`.
* **Content calendar:** plan posts as draft, ready or published.
* **Brands:** store guidelines (palette, tone, do's and don'ts, logo) and ambassadors. One organization can
  manage many brands.

## Assets & Projects
* **Gallery:** filter, favourite, tag, multi-select, add to a project, export as ZIP (PNG, JPEG or WebP, with an
  AI-generated label in every file and in the manifest), or delete (soft delete, then purge after the retention
  period).
* **Projects:** folders, tags, notes, duplicate, archive, revision log and saved settings.
* **Report misuse:** use **Report** on any image or model.

## Billing
See your plan, credits, monthly usage and transactions. Subscription changes and credit purchases create invoices
that activate once payment is confirmed.

## Settings
Profile, theme, beginner/advanced mode, password, two-factor authentication, active sessions, devices, API keys,
and organizations: create one, switch between them, manage members, roles and teams, and (as an admin) set
policies.

## Desktop app (Windows)
* **Sign-in:** signs in once, then registers the device. Device credentials are kept in Windows Credential
  Manager.
* **Local GPU & Offline:** detect GPUs, start or stop the local agent, install licensed models, and keep assets
  available offline.
* **Local jobs:** jobs submitted in **Local** mode run on your GPU, and appear in the same job lists as web jobs.
