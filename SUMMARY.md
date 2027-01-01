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

## In progress

- Milestone 1, on the branch `milestone-1`: two agents build the feedback system and write the
  README and the other documents.
- First evaluation of the free local AI with 30 descriptions.

## Next

- Improve the weak spots of the AI, make the pictures, the animation and the gallery.
- Check all example parts with an inspector, then run the code review and the security review.
- Merge Milestone 1. After that: feedback service, then roadmap tasks R1 to R8.

## Known limits

- The free local AI gets some new parts wrong, for example a jar lid without a closed top.
- Only Windows is tested so far.
- The GitHub check has not run yet. It runs with the first pull request.
