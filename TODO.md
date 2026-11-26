# ClusterProof: decisions and to-dos

Technical decisions and lab to-dos. Business decisions (naming, licensing costs, company)
live in the separate `clusterproof-business` repository.

## Decisions

| Decision | Date | Revisit when |
| --- | --- | --- |
| Container runtime: **OrbStack**, free personal tier, for the quickest setup with the fewest surprises | 2026-11-24 | Before the first paid work or forming a company; personal use is free, commercial use is not |
| Kubernetes in the lab: **kind**, not OrbStack's built-in Kubernetes | 2026-11-24 | Only if kind causes problems; kind gives multi-node clusters and matches Mokka's guides |

## Switching the container runtime

If OrbStack is replaced, Colima takes about 10 minutes, because everything else uses the
same `docker` command:

```bash
brew install colima docker docker-compose docker-buildx
colima start --cpu 6 --memory 12 --disk 100 --vm-type vz --vz-rosetta
docker run hello-world
```

## To-dos

- [x] Create the private GitHub repo with Claude Code
- [x] Note the Mac mini's chip and memory, and size the lab to fit (lab sized at 7 nodes, 40 mock GPUs; see lab/README.md)
- [x] Turn on Remote Login on the Mac mini
- [ ] Add the laptop's SSH key to the Mac mini
