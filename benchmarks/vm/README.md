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

## Validate staging and seal

From the repository root, run `bash benchmarks/vm/argus-m0-verify.sh` on the host while the guest is off. It checks the guest package records, a byte-for-byte SFTP round trip and explicit denial of shell access and TCP forwarding using a disposable overlay. It checks that the original disk hash is unchanged before sealing and verifying a new overlay's backing chain. The staging forward binds only to host loopback. It is not present in `offline-run`, which starts the guest with no NIC and captures serial output.

Receipt of the provisioning marker and host key is verified at the current checkpoint. The live check and sealing remain pending. An offline guest boot is only the VM boundary for the BusyBox gate. The container checks and official SastBench invocation are tracked separately in [SMOKE.md](../SMOKE.md).

## Resolve development dependencies

`bash benchmarks/vm/argus-m0-locks.sh` uses the host's trusted Python and uv, clean copies of the two manifests, and public PyPI. Run it where package-index access is approved. It publishes new lockfiles for review without installing dependencies. Follow the [dependency policy](../../docs/DEPENDENCIES.md) for artifact verification and isolated installation.
