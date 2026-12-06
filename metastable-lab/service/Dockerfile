FROM golang:1.26-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY *.go ./
RUN CGO_ENABLED=0 go build -o /service .

FROM alpine:3.22
COPY --from=build /service /service
EXPOSE 8080
ENTRYPOINT ["/service"]
