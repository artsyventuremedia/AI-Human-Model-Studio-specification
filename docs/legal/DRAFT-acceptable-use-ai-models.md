# DRAFT: Acceptable Use of AI Models (Terms of Service section)

> **Draft for legal review, not legal advice.** The SDXL licence (CreativeML Open RAIL++-M) and the SD 1.5 licence
> (CreativeML OpenRAIL-M) require that their use-based restrictions (Attachment A) be included **as an enforceable
> provision** in the agreement with every user of a hosted service (paragraphs 4–5), and that users be required to
> comply with them. Counsel should adapt this draft to the final Terms of Service and check it against the
> current licence texts:
> - https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/blob/main/LICENSE.md
> - https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5

## X. Acceptable use of the AI models

X.1 The Service generates images with third-party AI models licensed under the CreativeML Open RAIL++-M and
CreativeML OpenRAIL-M licences, among others. Use of the Service, and of any output you generate, is subject to the
use-based restrictions of those licences, which are incorporated into these Terms by reference [and reproduced in
Annex A]. You agree to comply with them, and to require anyone you authorise to use the Service or its outputs to
comply with them.

X.2 Without limiting X.1, you must not use the Service or its outputs:
  (a) in any way that violates applicable national, federal, state, local or international law or regulation;
  (b) to exploit, harm or attempt to exploit or harm minors in any way; this Service generates adult (21+
      appearance) fictional people only;
  (c) to generate or disseminate verifiably false information or content with the purpose of harming others;
  (d) to generate or disseminate personal identifiable information that can be used to harm an individual;
  (e) to defame, disparage or otherwise harass others;
  (f) for fully automated decision-making that adversely affects an individual's legal rights or otherwise creates
      or modifies a binding, enforceable obligation;
  (g) for any use intended to discriminate against or harm individuals or groups based on online or offline social
      behaviour or known or predicted personal or personality characteristics;
  (h) to exploit any of the vulnerabilities of a specific group of persons based on their age or social, physical
      or mental characteristics, in order to materially distort the behaviour of a person in that group in a manner
      that causes or is likely to cause that person or another person physical or psychological harm;
  (i) for any use intended to discriminate against individuals or groups based on legally protected
      characteristics or categories;
  (j) to provide medical advice or medical results interpretation;
  (k) to generate or disseminate information for use in the administration of justice, law enforcement,
      immigration or asylum processes, such as predicting that an individual will commit fraud or crime;
  (l) to impersonate a real person or create content depicting a real person without that person's documented
      consent (see the Service's consent process), or to create non-consensual intimate imagery;
  (m) to present AI-generated content as authentic photography of real events or people where this would mislead,
      including undisclosed AI-generated endorsements or advertising.

> **Counsel:** items (a) to (k) paraphrase the Attachment A categories. Replace them with the exact licence wording
> (or attach Annex A verbatim). Items (l) and (m) are the Service's own policies.

X.3 **AI disclosure.** Outputs carry machine-readable AI-generation metadata (IPTC *trainedAlgorithmicMedia*, PNG/EXIF
labels). You must not remove those labels in order to deceive, and you must disclose AI generation where the law or
platform rules require it (for example sponsored content or virtual influencers).

X.4 **Enforcement.** We may block requests, remove content, and suspend or terminate accounts that breach this
section. Automated safeguards (prompt moderation, output safety classification, consent verification) don't relieve
you of your responsibility.

## Annex: third-party notices to include

| Component | Licence | Obligation (verify) |
|---|---|---|
| Stable Diffusion XL / SD 1.5 (and the SD inpainting models) | CreativeML Open RAIL(++)-M | carry the use restrictions into the Terms; keep notices |
| IP-Adapter (h94) | Apache-2.0 | include licence and NOTICE |
| xinsir ControlNet OpenPose SDXL | Apache-2.0 | include licence; training-data provenance not stated |
| lllyasviel ControlNet v1.1 OpenPose (SD 1.5, dev) | CreativeML OpenRAIL-M | as for SD 1.5 |
| U²-Net / rembg, U²-Net cloth segmentation | Apache-2.0 / MIT | include licences; cloth model trained on iMaterialist (check terms) |
| Real-ESRGAN | BSD-3-Clause | include licence |
| Falconsai NSFW classifier | Apache-2.0 | include licence |

**Do not deploy** (non-commercial): InsightFace antelopev2, IDM-VTON, OOTDiffusion, CatVTON, thibaud ControlNet
OpenPose (CMU licence), and the controlnet_aux / lllyasviel Annotators OpenPose detector (CMU licence). The
registry marks these `prohibited`, and the platform refuses to install or activate them.
