from platforms import facebook, hashnode, instagram, linkedin, reddit, snapchat, twitter

PLATFORMS = {"instagram": instagram, "twitter": twitter, "snapchat": snapchat, "linkedin": linkedin,
             "facebook": facebook, "reddit": reddit, "hashnode": hashnode}

HINTS = {
    "instagram": "nasa", "twitter": "NASA", "snapchat": "kyliejenner", "linkedin": "satyanadella or company/microsoft",
    "facebook": "NASA", "reddit": "u/spez or r/dataisbeautiful", "hashnode": "sandeep",
}
COST = {
    "instagram": "Apify, about $3 per 1,000 posts", "twitter": "Apify, about $0.40 per 1,000 tweets",
    "snapchat": "Free (public page, latest ~12 Spotlights)", "linkedin": "Apify, about $2 per 1,000 posts",
    "facebook": "Apify, about $5 per 1,000 posts", "reddit": "Apify, about $1 per 1,000 posts", "hashnode": "Free (public API)",
}
