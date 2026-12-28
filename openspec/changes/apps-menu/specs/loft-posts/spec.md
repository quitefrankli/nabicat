# Spec Delta

## MODIFIED Requirements

### Requirement: Contents card
Every Loft page (the front page, topic pages, post pages and the new-post and edit pages) SHALL show a contents card listing each topic that has at least one post listed for the viewer, ordered by the date of its most recent such post, newest first, with the number of such posts. The page being shown SHALL be marked; on a post or edit page, the post's topic SHALL be marked. Except on the front page, the card's heading SHALL lead to `/`.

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
- **THEN** that topic is listed first

#### Scenario: Hidden post does not move its topic
- **WHEN** the most recent post of a topic is restricted
- **THEN** visitors see the topic placed by its most recent public post

#### Scenario: Back to the front page
- **WHEN** a visitor on a topic or post page follows the contents card's heading
- **THEN** the front page opens

### Requirement: Scrapbook on phones
At narrow viewport widths the front page and topic pages SHALL use a layout made for phones. The collage SHALL show no more than the configured phone picture count, and the contents card SHALL stay folded until opened, naming the topic shown or marked, if any. Nothing SHALL make the page scroll sideways.

#### Scenario: Phone-width viewport
- **WHEN** `/` is shown at 375px wide
- **THEN** the collage shows at most the phone picture count, the contents card is folded, and the page does not scroll sideways
