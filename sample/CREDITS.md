# Sample photo credits

All six photos are public domain or CC0 (checked on Wikimedia Commons, 2026-12). Captions are written for this demo. 'Number' is the file name in `sample/photos/`.

| Number | Title on Wikimedia Commons | Licence | Author | Page |
|---|---|---|---|---|
| 01 | Grand Canyon National Park, Sunrise February 10, 2013 1389 - Flickr - Grand Canyon NPS.jpg | Public domain | Grand Canyon National Park | https://commons.wikimedia.org/wiki/File:Grand_Canyon_National_Park,_Sunrise_February_10,_2013_1389_-_Flickr_-_Grand_Canyon_NPS.jpg |
| 02 | Mountain Goats in Glacier National Park.jpg | CC0 | Naturedata | https://commons.wikimedia.org/wiki/File:Mountain_Goats_in_Glacier_National_Park.jpg |
| 03 | Maple Glade rainforest, Olympic National Park, 2011 (1).jpg | CC0 | DimiTalen | https://commons.wikimedia.org/wiki/File:Maple_Glade_rainforest,_Olympic_National_Park,_2011_(1).jpg |
| 04 | Maple Glade rainforest, Olympic National Park, 2011 (2).jpg | CC0 | DimiTalen | https://commons.wikimedia.org/wiki/File:Maple_Glade_rainforest,_Olympic_National_Park,_2011_(2).jpg |
| 05 | Olympic National Park (22476957334).jpg | Public domain | Olympic National Park | https://commons.wikimedia.org/wiki/File:Olympic_National_Park_(22476957334).jpg |
| 07 | Clearing Going-to-the-Sun Road in April, Glacier National Park, Montana, USA.jpg | Public domain | Photographer, Erich Peitzsch, USGS | https://commons.wikimedia.org/wiki/File:Clearing_Going-to-the-Sun_Road_in_April,_Glacier_National_Park,_Montana,_USA.jpg |

To rebuild the sample clips: `python3 make_album.py sample "Sample: National Parks" sample/captions.json "Demo album"` then `python3 anim_trip.py trips/sample` (delete the existing clips first: it skips clips that exist). Photo 07 becomes clip 06. The finished clips are already in `trips/sample/clips/`.
