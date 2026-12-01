[.items[].status.containerStatuses[]? |
  select(.name == "gateway" or .name == "ui") | {name, image, imageID}]
| sort_by(.name)
| if map(.name) == ["gateway", "ui"]
    and map((.imageID // "") | sub("^docker-pullable://"; ""))
      == [$release[0].images.gateway, $release[0].images.ui]
  then .
  else error("Running browser images differ from the selected repositories or digests.")
  end
