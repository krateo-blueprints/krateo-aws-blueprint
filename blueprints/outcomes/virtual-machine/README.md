# AWS virtual machine

A Linux machine on AWS that you can log in to over SSH, from one short form.

**Status: alpha, not yet proven on AWS.** The chart renders and its fields match the ACK ec2 controller v1.28.0
CRDs. It has not been created and deleted in a real account yet. Do not release it as an outcome before that.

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

- The ACK ec2 controller, version 1.25.0 or later. Older versions don't know `Instance.spec.securityGroupRefs`,
  so they can't attach the firewall this blueprint creates.
- AWS credentials for that controller. Besides EC2 they need `ssm:GetParameters`, because AWS looks up the vendor's
  current image when the machine is created.

## Log in

```sh
kubectl get instances.ec2.services.k8s.aws <name> -n <namespace> -o jsonpath='{.status.publicIPAddress}'
ssh ubuntu@<address>      # ec2-user@<address> on Amazon Linux
```

The address changes if the machine is stopped and started again.

## Good to know

- AWS charges for the machine, its disk and its public address for as long as the composition exists.
- **Deleting the composition deletes the machine and its disk, with everything on it.**
- Changing the key after creation does not change who can log in; the key is installed at first boot.
