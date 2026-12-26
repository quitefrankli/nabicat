# Spec Delta

## MODIFIED Requirements

### Requirement: Contents card
Every Loft page (the front page, topic pages, post pages and the new-post and edit pages) SHALL show a contents card listing "everything", which leads to `/`, and each topic that has at least one post listed for the viewer, ordered by the date of its most recent such post, newest first, with the number of such posts. The page being shown SHALL be marked; on a post or edit page, the post's topic SHALL be marked.

#### Scenario: Topic with only restricted posts
- **WHEN** an anonymous visitor opens `/` and a topic holds only restricted posts
- **THEN** that topic is not listed on the contents card

#### Scenario: Counts follow visibility
- **WHEN** a topic has two public posts and one unlisted post
- **THEN** the contents card shows 2 to a regular user and 3 to an admin

#### Scenario: Post page marks its topic
- **WHEN** a visitor opens a post in topic `cats`
- **THEN** the contents card is shown with `cats` marked

#### Scenario: Newest topic first
- **WHEN** a post is added to a topic that was last on the contents card
- **THEN** that topic is listed first, directly after "everything"

#### Scenario: Hidden post does not move its topic
- **WHEN** the most recent post of a topic is restricted
- **THEN** visitors see the topic placed by its most recent public post

### Requirement: Topic pages
`/loft/<topic>/` SHALL show, in the same scrapbook style, every post of that topic listed for the viewer, newest first, one piece per post captioned with its title. A piece SHALL show the post's cover: its raw-post cover, otherwise its first item thumbnail, otherwise its first image. A post without any of these SHALL appear as a note card with its title. A topic with exactly one post listed for the viewer SHALL redirect to that post. A topic with no post listed for the viewer SHALL respond as not found.

#### Scenario: Newest first
- **WHEN** a topic page shows two posts with different dates
- **THEN** the more recent post appears first

#### Scenario: Raw post without a cover
- **WHEN** a topic of several posts holds a raw post with no cover
- **THEN** it appears as a note card with its title

#### Scenario: Restricted topic for a visitor
- **WHEN** an anonymous visitor opens the page of a topic that holds only restricted posts
- **THEN** the response is 404

#### Scenario: Single post
- **WHEN** a visitor opens a topic that has one public post and one restricted post
- **THEN** they are taken to the public post
