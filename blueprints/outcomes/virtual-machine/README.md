# AWS virtual machine

A Linux machine on AWS that you can log in to over SSH, from one short form.

**Status: beta.** Created, used, edited and deleted on real AWS; see [Tested](#tested) for what that covers.

## What you get

- a virtual machine with a public address and an encrypted disk
- its own network, so nothing existing is touched
- a firewall that admits SSH only from the address range you name

## What you choose

| value | default | what it is |
|---|---|---|
| `sshPublicKey` | none, needed | the public half of your SSH key |
| `allowedCidr` | none, needed | the IPv4 range that may connect; the whole internet is refused |
| `region` | `eu-central-1` | where it runs |
| `operatingSystem` | `ubuntu-24.04` | or `amazon-linux-2023` |
| `size` | `small` | `small`, `medium` or `large` |
| `diskGiB` | `20` | size of the encrypted disk |

## Before you install

- The ACK EC2 operator, version 1.25.0 or later: install `krateo-aws-ack-ec2-crds` first, then `krateo-aws-ack-ec2`.
  See [Installing the operators](../../../docs/installing-controllers.md). Older versions don't know `Instance.spec.securityGroupRefs`,
  so they can't attach the firewall this blueprint creates.
- AWS credentials for that operator. Besides EC2 they need `ssm:GetParameters`, because AWS looks up the vendor's
  current image when the machine is created.

## Log in

```sh
kubectl get instances.ec2.services.k8s.aws -n <namespace> -l krateo.io/composition-name=<name> -o jsonpath='{.items[0].status.publicIPAddress}'
ssh ubuntu@<address>      # ec2-user@<address> on Amazon Linux
```

The address changes if the machine is stopped and started again.

## Good to know

- AWS charges for the machine, its disk and its public address for as long as the composition exists.
- **Deleting the composition deletes the machine and its disk, with everything on it.**
- **There is no backup.** Copy what you need to keep.
- Region, operating system, size, disk and SSH key can't be changed after creation. The composition refuses it with a sentence and the
  machine keeps running; set the field back and it continues. To change who can log in, edit `~/.ssh/authorized_keys` on the machine.
- `allowedCidr` can be changed at any time.
- Under constant full load AWS charges extra for the CPU of these machine types (T3).

## Tested

On 22 December 2026, on real AWS in `eu-central-1`, with ACK EC2 operator 1.28.0 and core-provider 2.13.183:

| | |
|---|---|
| Created | SSH login after 44 seconds |
| Used | Ubuntu 24.04 with 2 vCPU, 2 GiB of memory and a 20 GiB encrypted disk; it reaches the internet, and only the named address can connect |
| Left running | nothing was replaced. On every comparison the operator logs an update for five fields (`imageID` and `blockDeviceMappings` of the machine; `availabilityZone`, `availabilityZoneID` and `ipv6Native` of the subnet). By its source code it sends nothing to AWS for them |
| Edited | a new region, system, size, disk or SSH key was refused with a sentence, and the same machine kept running; a new address range reached the firewall |
| Deleted | gone from AWS after 57 to 103 seconds, nothing left behind; also while a change was being refused |
| Cost while running | about USD 23 a month before VAT in the small size (prices of that day) |

**Not tested yet:** a machine stopped, started or terminated in the AWS console, Amazon Linux, the medium and large sizes,
other regions, and disks other than 20 GiB.
