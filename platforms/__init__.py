from platforms import facebook, github, hashnode, instagram, linkedin, reddit, snapchat, twitter

PLATFORMS = {"instagram": instagram, "twitter": twitter, "snapchat": snapchat, "linkedin": linkedin,
             "facebook": facebook, "reddit": reddit, "hashnode": hashnode, "github": github}

HINTS = {
    "instagram": "nasa", "twitter": "NASA", "snapchat": "kyliejenner", "linkedin": "satyanadella or company/microsoft",
    "facebook": "NASA", "reddit": "u/spez or r/dataisbeautiful", "hashnode": "sandeep",
    "github": "torvalds",
}
COST = {
    "instagram": "Paid scraper, about $3 per 1,000 posts", "twitter": "Paid scraper, about $0.40 per 1,000 tweets",
    "snapchat": "Free (public page, latest ~12 Spotlights)", "linkedin": "Paid scraper, about $2 per 1,000 posts",
    "facebook": "Paid scraper, about $5 per 1,000 posts", "reddit": "Paid scraper, about $1 per 1,000 posts", "hashnode": "Free (public API)",
    "github": "Free (GitHub GraphQL API, needs GITHUB_TOKEN)",
}
