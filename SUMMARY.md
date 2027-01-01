# PartWhisper: summary

## Done

- The plan is approved, and the project is connected to GitHub with its topics, security reporting
  and a protected main branch.
- The 3D core works: all 12 example parts build correctly, also with 200 random slider settings each.
- The checks work: stress and bending match textbook formulas, and the app finds a way to print
  without supports. It can also search for a lighter version of a part.
- The interface works with the real 3D core and checks. A moved slider shows the new part in about
  0.2 seconds, and the strength check of the wall bracket takes about 9 seconds.
- The AI part is connected. It works with a free AI on the computer. Paid AI services are only tested
  with prepared answers.
- First evaluation of the free AI: 34 of 36 tasks passed the automatic checks.
- The free AI got better at everyday parts such as lids, hooks and trays. Of 16 completely new
  descriptions, 13 gave a good part at the first try, in about 7 seconds each.
- The README and the other documents are written. The start guide was followed in a fresh folder on
  Windows.
- The gallery page shows all 12 example parts in 3D. It goes online after the merge.
- The feedback system is built and tested with made-up messages. It is not live yet.
- An inspector without access to the code checked all 12 example parts. Two could not be used (the
  pegboard hook and the phone stand). They were rebuilt, and now all 12 match their description.
- A code review and a security review looked at everything except the newest AI changes. Their findings
  in the interface, the server, the key store and the feedback system are fixed.
- The strength check is corrected: it had said "Looks OK" for some parts that were too weak. All cases
  from the review now get the right answer, and the 12 example parts keep theirs.
- The license is Apache-2.0, the same as CadQuery. It fits all packages that are used.

## In progress

- Milestone 1, on the branch `milestone-1`. Nothing is merged into `main` before all serious findings are
  fixed and checked again.
- A reviewer checks the corrected strength check once more.
- An agent fixes what two reviews found in the AI part, for example "no screws" that still gave screw
  holes, and a load that changed its direction.

## Next

- Evaluate both free AI models again, and make the pictures and the animation.
- Inspect 10 new parts that the AI makes, and review the newest changes again.
- Merge Milestone 1. After that: feedback service, then roadmap tasks R1 to R8.

## Known limits

- The free local AI still gets some unusual parts wrong.
- Only Windows is tested so far.
- The GitHub check has not run yet. It runs with the first pull request.
