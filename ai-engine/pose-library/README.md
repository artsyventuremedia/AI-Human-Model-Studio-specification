# Pose library

This folder holds OpenPose skeleton images, one per photoshoot pose preset (`<preset>.png`, for example
`walking.png` or `seated.png`). They are used only when the `controlnet-openpose-sdxl` registry entry is approved and
installed.

Without these skeletons, or without that model, pose presets fall back to prompt-only posing. In that case the job's
result carries the `pose_prompt_only` flag.

To generate skeletons from licensed reference photos you own, run `PoseControl.extract()`, which uses the
`controlnet_aux` OpenPose detector. That requires the `pose_detector` registry entry to be approved.
