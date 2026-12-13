# Disposable benchmark VM

The CachyOS host runs trusted Argus development. The Ubuntu Server 24.04 LTS guest isolates benchmark preparation and testing. The scripts in this directory supersede the copies originally prepared under `~/Downloads`. The VM disk, ISO, keys and logs remain in the private `~/Downloads/argus-m0-vm` directory outside this Git checkout.

## Provision the base

Run the host launcher as a regular user with access to KVM. It needs Bash, QEMU, qemu-img, GTK display support, xorriso, GnuPG, OpenSSH clients, curl and Python. The live verification helper also uses jq. From the repository root:

```bash
bash benchmarks/vm/argus-m0-vm.sh prepare
bash benchmarks/vm/argus-m0-vm.sh install
```

Use `reuse-media` instead of `prepare` on the host with the existing verified portfolio installer. It copies the installer and verification inputs and rechecks the signed manifest and ISO. It does not open the portfolio guest disk. The installer runs with no virtual NIC. Install to the dedicated virtual disk and use hostname `argus-benchmark` and username `argus`.

After installation and guest shutdown, run `bash benchmarks/vm/argus-m0-vm.sh provision`. The host attaches a read-only seed ISO and restricts guest networking to a TLS forward serving the named package and Python release sources. Run this block in the guest:

```bash
sudo mkdir -p /mnt/argus-provision &&
sudo mount -o ro,nodev,nosuid,noexec -L ARGUS_PROVISION /mnt/argus-provision &&
sudo bash /mnt/argus-provision/provision.sh
```

The guest installs signed Ubuntu packages, verifies the pinned CPython archive, and configures a dedicated public-key-only SFTP account. On success it writes `ARGUS_PROVISION_OK` and its public host key to serial, then shuts down. The host records that key for the staging endpoint.

## Repair the existing guest, then validate staging and seal

The saved SSH log reached subsystem negotiation and returned `subsystem request failed`.
The account already forced internal SFTP, but the dedicated SSH daemon had no
`Subsystem sftp internal-sftp` declaration to recognize the client's request.
The repair also confines the account to a root-owned filesystem jail, with
`/incoming` as its only writable directory, and enables one targeted agent-denial
diagnostic on the private VM serial log. It preserves both SSH keys and does
not install packages. The root-owned jail directory has mode 0755, so the
staging user can enter it but cannot write there. The staging-owned upload
directory has mode 0700, so other unprivileged users cannot access it.

On the **CachyOS host**, from the repository root, with the Argus VM stopped:

```bash
bash benchmarks/vm/argus-m0-vm.sh repair
```

This checks the candidate disk, mounts no host directories and boots the
unsealed VM with no network interface and a read-only repair CD. It opens a
console and has a 10-minute outer deadline. If it times out or exits before
guest shutdown, stop and inspect the private serial log before retrying.

Log in as `argus` in the **Ubuntu guest console**, then run:

```bash
sudo -v &&
sudo mkdir -p /mnt/argus-repair &&
sudo timeout -k 2s 20s mount -o ro,nodev,nosuid,noexec -L ARGUS_REPAIR /mnt/argus-repair &&
sudo timeout -k 2s 30s bash /mnt/argus-repair/repair.sh &&
sudo systemctl poweroff
```

The script checks the guest identity and validates the proposed config before
installing it. Expect `ARGUS_SFTP_REPAIR_OK` followed by the console closing
after Ubuntu powers off. Stop on any error or missing marker. The command
changes only the guest's dedicated staging service and directories.

After the host prompt returns, run on **CachyOS**:

```bash
bash benchmarks/vm/argus-m0-verify.sh
```

The verifier boots a throwaway overlay with a loopback-only SSH listener.
An overlay stores its writes separately while reading the candidate disk
underneath, so the live tests do not write the candidate. The verifier checks
the pinned server key, byte-for-byte round trip, jail access, shell and command
denials, and TCP, Unix socket and agent forwarding denials. For agent forwarding
it uses an empty temporary agent and checks both the client request and
the guest SSH daemon's rejection. A timeout or generic connection failure is
not evidence of a denial. Package inventory remains provisioning evidence;
the staging account cannot read the guest package database through the jail.

The verifier requests an ACPI power button event over a private local socket
and requires the guest shutdown event, a clean QEMU exit and listener removal.
Only then does it verify the candidate disk and hash, seal it as a read-only
`base.qcow2`, and create and check a new overlay and its backing chain. It
rechecks the sealed base against the same hash. Expect
`Staging validated and base sealed` and the private evidence and overlay paths.
If any step fails, stop and keep the printed evidence directory. If the disk
was already renamed to `base.qcow2`, inspect that state before retrying.
Do not start the BusyBox or evaluator checks until staging and sealing pass.
See [SMOKE.md](../SMOKE.md) for later gates.

## Resolve development dependencies

`bash benchmarks/vm/argus-m0-locks.sh` uses the host's trusted Python and uv, clean copies of the two manifests, and public PyPI. Run it where package-index access is approved. It publishes new lockfiles for review without installing dependencies. Follow the [dependency policy](../../docs/DEPENDENCIES.md) for artifact verification and isolated installation.

## Staging result and next gate

The staging gate passed in private run `run.verify.s96lhoIC`. Saved evidence shows
matching transfer bytes, jail and forwarding denials, the client agent request
and guest refusal, and a QEMU guest-initiated shutdown. The read-only sealed
base rehashed correctly. `run.xICAlr17/guest.qcow2` passed QCOW2 integrity and
points to that base. A host check found no QEMU process or staging listener.

The [BusyBox gate](BUSYBOX_GATE.md) passed on the disposable staging overlay.
The native ownership probes passed in `run.OrseJDMm`, `run.vP38GXBc` and
`run.CdzlbApr`. The [product isolation gate](../../docs/M0_RUNTIME_QUALIFICATION.md#q06-product-isolation)
uses a fresh overlay and the short CD wrapper command. The product and
evaluator topologies still require separate live evidence.
