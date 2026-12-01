# apollo-blog-rss

Generates an RSS 2.0 feed from the Apollo Research blog
(https://www.apolloresearch.ai/blog).

The site is a Webflow build with no official feed, so the script scrapes the
blog listing for each post's date, title and summary, then fetches each article
for its full text and hero image.