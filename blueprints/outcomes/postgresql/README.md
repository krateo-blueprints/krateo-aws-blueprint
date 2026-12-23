# AWS PostgreSQL database

After this, you can open a PostgreSQL database from your AWS virtual machine.

**Status: beta.** Created, used, edited and deleted on real AWS; see [Tested](#tested) for what that covers.

## What you get
- a PostgreSQL 17 database named `app`, with encrypted storage
- a network place of its own, without a route to the internet
- a firewall that admits only the one virtual machine you name
- a backup every day, kept for 7 days
- a ConfigMap with everything needed to connect except the password

It runs in one availability zone. If that zone fails, the database is away until AWS has it back.

## What you choose

| Field | Meaning |
|---|---|
| Virtual machine | the AWS virtual machine that uses the database; can't be changed later |
| Secret with the password | the name of a Secret with the key `password` |
| Size | small, medium or large |
| Storage | 20 GiB or more; it can grow, never shrink |
| When deleted | keep a final backup, or delete everything |

## What must exist first
- a machine created with the **AWS virtual machine** blueprint, in the same namespace
- the ACK operators for EC2 (1.25.0 or later) and RDS (1.16.1 or later), with permission to manage databases, subnets and security groups
- a Secret with the password, in the same namespace:

```
kubectl create secret generic my-database-password -n <namespace> --from-file=password=/dev/stdin
```
Type the password and press Ctrl-D twice, without Enter, so that no line break becomes part of it. It needs 8 to 128 characters, without
spaces, slashes, `@` or quotes.

## Connect
AWS needs about 8 minutes to create the database. Then:
```
kubectl get configmap -n <namespace> -l krateo.io/composition-name=<name>,app.kubernetes.io/part-of=aws-postgresql -o jsonpath='{.items[0].data.PGHOST}'
```
On the machine (Ubuntu):
```
sudo apt-get update && sudo apt-get install -y postgresql-client
psql "host=<PGHOST> dbname=app user=postgres sslmode=require"
```

## Change it later
- **Size:** the database restarts, which takes some minutes.
- **Storage:** AWS accepts one change every six hours.
- **Password:** create a new Secret and enter its name. Editing the old Secret changes nothing in the database.

## Cost and deletion
- AWS charges for the database, its storage and its backups for as long as the composition exists.
- **Deleting the composition deletes the database.** By default one last snapshot stays in the AWS account and costs a little until
  somebody deletes it there. With `delete-everything` the data is gone for good.
- Delete the database before its machine. The other way round, the machine's network stays until the database is gone.

## Tested
On 23 December 2026 in Frankfurt (eu-central-1), through Krateo (core-provider 2.13.186), with the operators' charts 0.5.2:

| What | Result |
|---|---|
| Machine and database ordered at the same moment | ready to use after 8 minutes |
| Connection from the machine | encrypted; a table written and read |
| Reachable from outside | no; private, and the firewall admits no address range |
| A new password through a new Secret | works |
| Three minutes without a change | nothing changes by itself |
| Deleting the database | gone after about 6 minutes, the final backup is there, the machine keeps working |
| Deleting the machine afterwards | nothing left in AWS |

In a cluster without AWS: every refusal, including a second database on the same machine and storage that shrinks.

**Not tested yet:** a larger size or more storage on a running database, restoring a backup, `delete-everything` on AWS, the medium and
large sizes, other regions, and the machine deleted before its database.
