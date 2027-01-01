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
- The free AI handles everyday parts such as lids, hooks and trays well, in about 5 seconds each.
- Ten unusual new parts were made by four AI models and checked by an inspector who did not know which
  model made which. Right parts: free local AI 1 of 10, Haiku 6, Sonnet 10, Opus 10. The Claude models
  were played by agents, so nothing was paid. Sonnet is now the recommended paid model.
- The text under a new part is now written by our own code from the finished part, not by the AI.
- The README and the other documents are written. The start guide was followed in a fresh folder on
  Windows.
- The gallery page shows all 12 example parts in 3D. It goes online after the merge. A page with
  pictures, sizes and check results of all 12 is ready too.
- The feedback system is built and tested with made-up messages. It is not live yet.
- An inspector without access to the code checked all 12 example parts. Two could not be used (the
  pegboard hook and the phone stand). They were rebuilt, and now all 12 match their description.
- Three code reviews and three security reviews are done. The last security review found nothing
  serious. All findings that had to be fixed are fixed. The newest fixes are still to be confirmed.
- The strength check is corrected: it had said "Looks OK" for some parts that were too weak. A second
  review confirmed this and found smaller points, which are fixed too. The app now also says when
  several hooks share one load. The 12 example parts keep their results.
- The license is Apache-2.0, the same as CadQuery. It fits all packages that are used.

## In progress

- Milestone 1, on the branch `milestone-1`. Nothing is merged into `main` before all serious findings are
  fixed and checked again.
- The reviews of the new AI part found no serious security hole, but five mistakes that had to be fixed.
  For example, holes in an upper shelf also went through the floor below. They are fixed, and the
  reviewers check the fixes now.
- Roadmap tasks on their own branch: the fall-over warning, 3MF export, the library of saved parts, a
  page about the stress check and examples of every feature are built. The PDF drawing and the Hebrew and
  German interface are being built.

## Next

- Evaluate both free AI models again.
- Make the pictures and the animation, and review the newest changes.
- Merge Milestone 1. After that: feedback service, then roadmap tasks R1 to R8.

## Known limits

- The free local AI gets most unusual parts wrong. A stronger model with your own key helps. The app and
  the README say so.
- Only Windows is tested so far.
- The GitHub check has not run yet. It runs with the first pull request.
