# Experiment 5 — synthetic filesystem diagnostics

Status: prepared for review. Manual dispatch only. One standard public macos-26 job, 15-minute timeout. The sparse checkout selects the diagnostic script only. No installs, Apple accounts, sudo, physical devices, OS downloads, image uploads or application execution. No Apple filesystem sealing or authentication operations.

## Previous evidence retained

Runs 52977466127 and 52978623681 already exercised a small writable APFS image, ordinary hard links, extended attributes and cleanup. Runs 52981212553 and 52984812267 established diagnostic application compilation. Those workflows, their source, the MIT license and existing local logs remain separate and unchanged. No application builds run here.

## What is still unknown

The upstream reference is nfzerox/macOSOniPad bd2d1ca. Its source/scripts/build-rootfs-tar.sh lines 32–39 and 183–198 use a 64g sparse APFS workspace and COPYFILE_DISABLE=1 PAX creation. Its stage-rootfs.sh uses rsync -aH and ditto. The following probe tests those ordinary operations with invented data only.

1. Record OS and binary availability. Check the on-disk paths for newfs_apfs and apfs_prepare_cryptex only. Presence cannot establish authorization or functionality.
2. Create one blank 64g sparse APFS image in unique runner temporary storage. Require at least 4 GiB host free as a conservative experiment guard. Measure apparent image bytes, allocated blocks, APFS capacity and host free bytes. Write at most 512 MiB of random data, sampling at 64, 256 and 512 MiB. The bulk file is never archived.
3. Detach and reopen the same image. Verify the bulk SHA-256 and compare fixture metadata before and after remount. Delete only the synthetic bulk file. Measure deletion and detach effects without compaction.
4. Independently restore into distinct empty directories using upstream-style PAX creation, default PAX creation, ditto and rsync -aH. Both tar cases use the runner's ordinary tar -xpf extraction. Each method is compared with the original manifest. Failures or differences are reported after the other methods run.
5. Compare file inventory, hashes, relative symlink target, hard-link identity, numeric owner/group, modes, whole-second modification times, ACL entries, user flags, xattrs, synthetic resource fork and whether a 32 MiB sparse fixture remains sparsely allocated. Link metadata coverage is limited to lstat mode and ownership plus target. APFS allocation is not a map of individual extents.
6. Detach the owned image and remove its backing file. Log results in the job summary and console. No artifacts are uploaded. A difference is a finding about that method. Optional metadata that could not be seeded is an incomplete test.

## Interpretation and authorizations

A large logical capacity does not prove full-capacity writes, working space for real datasets or future runner capacity. Host free space can change independently. The workload does not test full-scale throughput, three simultaneous large archives, foreign ownership, privileged restoration, target-specific extraction, volume groups, signed or sealed volumes, system snapshots, device compatibility or installation.

Only runner-provided utilities and synthetic data are in scope. Real Apple resources require applicable access and licensing from Apple. Hosted use or redistribution is not established by a successful synthetic test. Any privileged or device-specific work would require separate scope and appropriate authorization. No such access is requested for this experiment.
